import ast


OPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.FloorDiv: "div", ast.Mod: "mod"}
CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}


class Unsupported(ValueError):
	def __init__(self, node, reason):
		self.node = node
		super().__init__(reason)


def c_name(name):
	if name.isascii():
		return "v_" + name
	return "u_" + name.encode().hex()


class Lower:
	def __init__(self):
		self.locals = set()
		self.params = set()
		self.slots = {}
		self.lines = []
		self.temps = 0
		self.depth = 1

	def emit(self, line):
		self.lines.append("\t" * self.depth + line)

	def temp(self, c_type="int64_t"):
		name = f"t{self.temps}"
		self.temps += 1
		self.emit(f"{c_type} {name};")
		return name

	def checked(self, op, left, right):
		out = self.temp()
		if op in ("div", "mod"):
			self.divmod(op, left, right, out)
		else:
			self.emit(f"if (__builtin_{op}_overflow({left}, {right}, &{out})) return false;")
		return out

	def divmod(self, op, a, b, out):
		self.emit(f"if ({b} == 0) return false;")
		if op == "mod":
			self.emit(f"{out} = ({b} == -1) ? 0 : {a} % {b};")
			self.emit(f"if ({out} && ({out} < 0) != ({b} < 0)) {out} += {b};")
		else:
			self.emit(f"if ({a} == INT64_MIN && {b} == -1) return false;")
			self.emit(f"{out} = {a} / {b};")
			self.emit(f"if ({a} % {b} && ({a} < 0) != ({b} < 0)) --{out};")

	def literal(self, node, value):
		if not -(1 << 63) <= value < 1 << 63:
			raise Unsupported(node, "integer literal does not fit int64_t")
		if value == -(1 << 63):
			return "INT64_MIN"
		return f"INT64_C({value})"

	def expr(self, node):
		if isinstance(node, ast.Name):
			if node.id not in self.locals:
				raise Unsupported(node, f"{node.id}: not a known integer local")
			return c_name(node.id)
		if isinstance(node, ast.Constant) and type(node.value) is int:
			return self.literal(node, node.value)
		if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
			arg = node.operand
			if isinstance(arg, ast.Constant) and type(arg.value) is int:
				return self.literal(node, -arg.value)
			return self.checked("sub", "INT64_C(0)", self.expr(arg))
		if isinstance(node, ast.BinOp) and type(node.op) in OPS:
			left = self.expr(node.left)
			right = self.expr(node.right)
			return self.checked(OPS[type(node.op)], left, right)
		raise Unsupported(node, f"{type(node).__name__}: unsupported integer expression")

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
		self.emit(f"{c_name(name)} = {value};")
		self.locals.add(name)

	def statement(self, stmt):
		if isinstance(stmt, ast.Assign):
			if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
				raise Unsupported(stmt, "expected assignment to one local")
			self.store(stmt.targets[0].id, self.expr(stmt.value))
		elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name) and type(stmt.op) in OPS:
			left = self.expr(stmt.target)
			right = self.expr(stmt.value)
			self.store(stmt.target.id, self.checked(OPS[type(stmt.op)], left, right))
		elif isinstance(stmt, ast.If):
			return self.branch(stmt)
		elif isinstance(stmt, ast.Return) and stmt.value is not None:
			value = self.expr(stmt.value)
			self.emit(f"*out = {value};")
			self.emit("return true;")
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

	def missing_return(self, fn):
		raise Unsupported(fn, "expected an integer return on every path")

	def function(self, fn):
		args = fn.args
		params = args.posonlyargs + args.args
		if fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs or args.defaults:
			raise Unsupported(fn, "expected plain positional parameters")
		self.params = {p.arg for p in params}
		self.locals = self.params.copy()
		body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
		self.returns_int = self.block(body)
		if not self.returns_int:
			self.missing_return(fn)

		sig = [f"int64_t {c_name(p.arg)}" for p in params] + ["int64_t *out"]
		head = f"bool untype_{c_name(fn.name)}({', '.join(sig)})"
		decls = [f"\tint64_t {c_name(name)};" for name in self.slots]
		return "\n".join([head, "{", *decls, *self.lines, "}"])


def translate(path):
	tree = ast.parse(path.read_bytes(), filename=str(path))
	compile(tree, str(path), "exec", dont_inherit=True)
	code = ["#include <stdbool.h>\n#include <stdint.h>"]
	skipped = []
	native = {}
	funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
	names = [fn.name for fn in funcs]
	for fn in funcs:
		try:
			if names.count(fn.name) != 1:
				raise Unsupported(fn, "duplicate function name")
			if isinstance(fn, ast.AsyncFunctionDef) or getattr(fn, "type_params", ()):
				raise Unsupported(fn, "async or generic function")
			code.append(Lower().function(fn))
			native[fn.name] = fn
		except Unsupported as exc:
			node = exc.node
			skipped.append(f"{path}:{node.lineno}:{node.col_offset + 1}: {fn.name}: {exc}")
	return tree, "\n\n".join(code) + "\n", native, skipped
