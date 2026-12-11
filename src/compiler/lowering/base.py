import ast

from ..common import Unsupported, assigned_names, c_name, without_docstring
from .integers import CMP, INT, OPS, IntegerLowering
from .loops import RangeLowering


class Lower(IntegerLowering, RangeLowering):
	def __init__(self):
		self.locals = set()
		self.params = set()
		self.slots = {}
		self.lines = []
		self.temps = 0
		self.depth = 1
		self.loops = []
		self.shadowed = set()

	def emit(self, line):
		self.lines.append("\t" * self.depth + line)

	def temp(self, c_type="int64_t", suffix=""):
		name = f"t{self.temps}"
		self.temps += 1
		self.emit(f"{c_type} {name}{suffix};")
		return name

	def condition(self, node):
		if isinstance(node, ast.Constant) and type(node.value) is bool:
			return "true" if node.value else "false"
		if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
			return f"!({self.condition(node.operand)})"
		if isinstance(node, ast.Compare) and len(node.ops) == 1:
			op = CMP.get(type(node.ops[0]))
			if op:
				return f"{self.expr(node.left)} {op} {self.expr(node.comparators[0])}"
		if isinstance(node, ast.BoolOp):
			flag = self.temp("bool")
			self.emit(f"{flag} = {self.condition(node.values[0])};")
			test = flag if isinstance(node.op, ast.And) else "!" + flag
			for item in node.values[1:]:
				self.emit(f"if ({test}) {{")
				self.depth += 1
				self.emit(f"{flag} = {self.condition(item)};")
				self.depth -= 1
				self.emit("}")
			return flag
		return f"{self.expr(node)} != 0"

	def branch(self, node):
		test = self.condition(node.test)
		before = self.locals.copy()
		self.emit(f"if ({test}) {{")
		self.depth += 1
		yes = self.block(node.body)
		assigned = self.locals
		self.depth -= 1

		self.locals = before
		no = False
		if node.orelse:
			self.emit("} else {")
			self.depth += 1
			no = self.block(node.orelse)
			self.depth -= 1
		self.emit("}")
		if no:
			self.locals = assigned
		elif not yes:
			self.locals &= assigned
		return yes and no

	def store(self, name, value):
		if name not in self.params:
			self.slots[name] = None
		self.emit(self.assignment(name, value))
		self.locals.add(name)

	def assignment(self, name, value):
		return f"{c_name(name)} = {value};"

	def assign(self, target, value):
		self.store(target.id, self.expr(value))

	def augassign(self, stmt):
		if not isinstance(stmt.target, ast.Name) or type(stmt.op) not in OPS:
			raise Unsupported(stmt, "AugAssign: unsupported statement")
		left = self.expr(stmt.target)
		right = self.expr(stmt.value)
		self.store(stmt.target.id, self.checked(OPS[type(stmt.op)], left, right))

	def return_value(self, stmt):
		if stmt.value is None:
			raise Unsupported(stmt, "Return: unsupported statement")
		value = self.expr(stmt.value)
		self.emit(f"*out = {value};")
		self.emit("return true;")

	def statement(self, stmt):
		if isinstance(stmt, ast.Assign):
			if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
				raise Unsupported(stmt, "expected assignment to one local")
			self.assign(stmt.targets[0], stmt.value)
		elif isinstance(stmt, ast.AugAssign):
			self.augassign(stmt)
		elif isinstance(stmt, ast.If):
			return self.branch(stmt)
		# For loops: dispatch by iterable type.
		elif isinstance(stmt, ast.For):
			return self.for_loop(stmt)
		# While loops re-evaluate their condition on each iteration.
		elif isinstance(stmt, ast.While):
			return self.while_loop(stmt)
		# Loop exits: break and continue are handled in loops.py.
		elif isinstance(stmt, (ast.Break, ast.Continue)):
			return self.loop_exit(stmt)
		elif isinstance(stmt, ast.Return):
			self.return_value(stmt)
			return True
		elif not isinstance(stmt, ast.Pass):
			raise Unsupported(stmt, f"{type(stmt).__name__}: unsupported statement")
		return False

	def block(self, body):
		done = False
		for stmt in body:
			if done:
				raise Unsupported(stmt, "unreachable statement")
			done = self.statement(stmt)
		return done

	def function_scope(self, fn, params):
		self.params = set(params)
		self.locals = self.params.copy()
		self.shadowed = self.params | assigned_names(fn)
		return without_docstring(fn)

	def local_type(self, name):
		return INT

	def local_declaration(self, name):
		return f"\t{self.local_type(name)} {c_name(name)};"

	def body(self, head):
		decls = [self.local_declaration(name) for name in self.slots]
		return "\n".join([head, "{", *decls, *self.lines, "}"])

	def function(self, fn):
		args = fn.args
		params = args.posonlyargs + args.args
		if fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs or args.defaults:
			raise Unsupported(fn, "expected plain positional parameters")
		body = self.function_scope(fn, (p.arg for p in params))
		if not self.block(body):
			raise Unsupported(fn, "expected an integer return on every path")

		sig = [f"{INT} {c_name(p.arg)}" for p in params] + [f"{INT} *out"]
		head = f"bool untype_{c_name(fn.name)}({', '.join(sig)})"
		return self.body(head)
