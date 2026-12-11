import ast

from ..common import Unsupported


# Used for definite assignment after a literal range, not for generating the loop.
def range_runs(args):
	bounds = []
	for node in args:
		if isinstance(node, ast.Constant) and type(node.value) in (int, bool):
			bounds.append(node.value)
		elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
			arg = node.operand
			if not isinstance(arg, ast.Constant) or type(arg.value) is not int:
				return False
			bounds.append(-arg.value)
		else:
			return False
	if len(bounds) == 1:
		return bounds[0] > 0
	start, stop, *tail = bounds
	step = tail[0] if tail else 1
	return start < stop if step > 0 else step < 0 and start > stop


class RangeLowering:
	def loop_target(self, target, value):
		self.store(target.id, value)

	# Check and prepare the one-, two-, or three-argument range forms.
	def range_bounds(self, node):
		call = node.iter
		if not isinstance(node.target, ast.Name):
			raise Unsupported(node.target, "expected one loop variable")
		if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "range":
			raise Unsupported(call, "expected for ... in range(...)")
		if "range" in self.shadowed:
			raise Unsupported(call, "range is shadowed")
		if not 1 <= len(call.args) <= 3 or call.keywords:
			raise Unsupported(call, "range needs one to three positional arguments")

		# Evaluate the range arguments once, before the loop starts.
		bounds = []
		for arg in call.args:
			value = self.expr(arg)
			slot = self.temp()
			self.emit(f"{slot} = {value};")
			bounds.append(slot)
		if len(bounds) == 1:
			start = self.temp()
			self.emit(f"{start} = 0;")
			return start, bounds[0], "1"
		if len(bounds) == 2:
			return *bounds, "1"
		self.emit(f"if ({bounds[2]} == 0) return false;")
		return bounds

	def for_loop(self, node):
		return self.for_range(node)

	def for_range(self, node):
		# Lower `for target in range(...)` to a C for loop.
		index, stop, step = self.range_bounds(node)
		more = self.temp("bool")
		self.emit(f"for ({more} = true; {more} && ({step} > 0 ? {index} < {stop} : {index} > {stop});")
		# A step outside int64_t has already passed the stop bound.
		self.emit(f"\t{more} = !__builtin_add_overflow({index}, {step}, &{index})) {{")
		before = self.locals.copy()
		loop = {"else": bool(node.orelse), "end": None}
		self.loops.append(loop)
		# Copy the counter to the Python target, then translate the loop body.
		self.depth += 1
		self.loop_target(node.target, index)
		self.block(node.body)
		self.depth -= 1
		self.loops.pop()
		self.emit("}")

		# A possibly empty range may leave its target unassigned.
		self.locals = before
		if range_runs(node.iter.args):
			self.locals.add(node.target.id)
		return self.loop_else(node, loop)

	# While loops re-evaluate the condition, including its emitted statements.
	def while_loop(self, node):
		before = self.locals.copy()
		loop = {"else": bool(node.orelse), "end": None}
		self.emit("while (true) {")
		self.depth += 1
		test = self.condition(node.test)
		self.emit(f"if (!({test})) break;")
		self.loops.append(loop)
		self.block(node.body)
		self.loops.pop()
		self.depth -= 1
		self.emit("}")
		self.locals = before
		return self.loop_else(node, loop)

	# Shared by for/else and while/else; a break skips the else body.
	def loop_else(self, node, loop):
		# Loop else runs after normal completion.
		if loop["end"] is None:
			return self.block(node.orelse)
		after_loop = self.locals.copy()
		# A break must jump past the entire else scope, not over managed locals.
		self.emit("{")
		self.depth += 1
		self.block(node.orelse)
		self.depth -= 1
		self.emit("}")
		self.locals &= after_loop
		self.emit(f"{loop['end']}: ;")
		return False

	# Translate break and continue for the innermost loop.
	def loop_exit(self, node):
		if not self.loops:
			raise Unsupported(node, "not in a native loop")
		loop = self.loops[-1]
		# Continue starts the next iteration of the current loop.
		if isinstance(node, ast.Continue):
			self.emit("continue;")
		# Break skips a loop's else block when one is present.
		elif loop["else"]:
			if loop["end"] is None:
				loop["end"] = f"loop_end_{self.temps}"
				self.temps += 1
			self.emit(f"goto {loop['end']};")
		else:
			self.emit("break;")
		return True
