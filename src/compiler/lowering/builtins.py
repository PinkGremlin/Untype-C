from ..common import Unsupported
from .integers import INT
from .values import BIG, BOOL, TEXT, TYPE, TYPE_NAMES


class BuiltinLowering:
	# Built-in calls share this dispatch and the same shadowing checks.
	BUILTINS = {"len": "builtin_len", "str": "builtin_str",
		"bool": "builtin_bool", "int": "builtin_int", "abs": "builtin_abs", "type": "builtin_type"}

	def builtin_arg(self, node, name, empty=False):
		if node.keywords or len(node.args) > 1 or (not empty and not node.args):
			raise Unsupported(node, f"{name}: expected {'zero or one' if empty else 'one'} positional argument")
		return self.value(node.args[0]) if node.args else None

	def builtin_len(self, node):
		value, kind = self.builtin_arg(node, "len")
		if kind != TEXT:
			raise Unsupported(node, "len needs a string")
		if self.bigints:
			return self.big_operand(f"untype_text_length({value})", INT), BIG

		return f"untype_text_length({value})", INT

	def builtin_str(self, node):
		arg = self.builtin_arg(node, "str", True)
		if arg is None:
			return self.join_text([])
		value, kind = arg
		shown = self.display(value, kind, node)
		return self.join_text([shown]) if kind == INT else (shown, TEXT)

	def builtin_bool(self, node):
		arg = self.builtin_arg(node, "bool", True)
		if arg is None:
			return "false", BOOL
		value, kind = arg
		if kind == BIG:
			return f"mpz_sgn({value}.value) != 0", BOOL

		if kind == TEXT:
			return f"({value}).len != 0", BOOL
		if kind is None:
			return "false", BOOL
		return f"({value}) != 0", BOOL

	def builtin_int(self, node):
		arg = self.builtin_arg(node, "int", True)
		if arg is None:
			if self.bigints:
				return self.temp(BIG), BIG

			return "INT64_C(0)", INT
		value, kind = arg
		if kind == BIG:
			return value, BIG
		if self.bigints and kind in (INT, BOOL):
			return self.big_operand(value, kind), BIG

		if kind not in (INT, BOOL):
			raise Unsupported(node, "int needs an integer or boolean")
		return value, INT

	def builtin_abs(self, node):
		value, kind = self.builtin_arg(node, "abs")
		if self.bigints and kind in (INT, BOOL):
			value, kind = self.big_operand(value, kind), BIG

		if kind == BIG:
			out = self.temp(BIG)
			self.emit(f"mpz_abs({out}.value, {value}.value);")
			return out, BIG

		if kind not in (INT, BOOL):
			raise Unsupported(node, "abs needs an integer or boolean")
		out = self.temp()
		self.emit(f"{out} = {value};")
		self.emit(f"if ({out} == INT64_MIN) return false;")
		self.emit(f"if ({out} < 0) {out} = -{out};")
		return out, INT


	def builtin_type(self, node):
		_, kind = self.builtin_arg(node, "type")
		if kind == BIG:
			kind = INT

		if kind not in TYPE_NAMES:
			raise Unsupported(node, "type: unsupported argument")
		return str(list(TYPE_NAMES).index(kind) + 1), TYPE
