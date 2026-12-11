import ast

from ..common import Unsupported, c_name


INT = "int64_t"
OPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.FloorDiv: "div", ast.Mod: "mod"}
CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}


class IntegerLowering:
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
