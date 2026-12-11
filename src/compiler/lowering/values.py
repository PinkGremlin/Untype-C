import ast

from ..common import Unsupported, c_name
from .base import Lower
from .integers import CMP, INT


BOOL, TEXT = "bool", "untype_text"


def text(value):
	raw = value.encode("utf-8")
	escaped = "".join(chr(b) if 32 <= b < 127 and b not in (34, 63, 92) else f"\\{b:03o}" for b in raw)
	return f'((untype_text){{"{escaped}", {len(raw)}}})'


class ScalarLowering(Lower):
	def __init__(self):
		super().__init__()
		self.types = {}

	def local_type(self, name):
		return self.types[name] or BOOL

	def store_value(self, target, value, kind):
		name = target.id
		if name in self.types and self.types[name] != kind:
			raise Unsupported(target, f"{name}: changes type")
		self.types[name] = kind
		self.store(name, value)

	def assign(self, target, value):
		self.store_value(target, *self.value(value))

	def loop_target(self, target, value):
		self.store_value(target, value, INT)

	def augassign(self, stmt):
		if not isinstance(stmt.target, ast.Name) or self.types.get(stmt.target.id) != INT:
			raise Unsupported(stmt, "augmented assignment needs an integer local")
		super().augassign(stmt)

	def value(self, node):
		if isinstance(node, ast.Name):
			if node.id not in self.locals:
				raise Unsupported(node, f"{node.id}: not a known local")
			return c_name(node.id), self.types[node.id]
		if isinstance(node, ast.Constant):
			if type(node.value) is str:
				try:
					return text(node.value), TEXT
				except UnicodeEncodeError:
					raise Unsupported(node, "string does not encode as UTF-8") from None
			if type(node.value) is bool:
				return ("true" if node.value else "false"), BOOL
			if node.value is None:
				return "false", None
		if isinstance(node, ast.Call):
			if isinstance(node.func, ast.Name) and node.func.id == "print":
				self.print_call(node)
				return "false", None
			return self.call(node)
		if isinstance(node, ast.Compare) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
			return self.condition(node), BOOL
		return super().expr(node), INT

	def expr(self, node):
		value, kind = self.value(node)
		if kind not in (INT, BOOL):
			raise Unsupported(node, "expected an integer or boolean")
		return f"({value})" if kind == BOOL else value

	def compare(self, node):
		if len(node.ops) != 1 or type(node.ops[0]) not in CMP:
			raise Unsupported(node, "expected a single value comparison")
		op = CMP[type(node.ops[0])]
		left, a = self.value(node.left)
		right, b = self.value(node.comparators[0])
		if a in (INT, BOOL) and b in (INT, BOOL):
			return f"({left}) {op} ({right})"
		if op not in ("==", "!="):
			raise Unsupported(node, "ordering needs numeric values")
		if a == b == TEXT:
			equal = f"untype_equal({left}, {right})"
			return equal if op == "==" else "!" + equal
		return "true" if (a == b) == (op == "==") else "false"

	def condition(self, node):
		if isinstance(node, ast.Compare):
			return self.compare(node)
		if isinstance(node, ast.BoolOp) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
			return super().condition(node)
		value, kind = self.value(node)
		if kind == TEXT:
			return f"{value}.len != 0"
		return f"({value}) != 0"

	def write_text(self, value):
		self.emit(f"if (!untype_write({value})) return false;")

	def print_value(self, value, kind):
		if kind == TEXT:
			self.write_text(value)
		elif kind == BOOL:
			self.write_text(f"({value}) ? {text('True')} : {text('False')}")
		elif kind is None:
			self.write_text(text("None"))
		else:
			self.emit(f'if (printf("%" PRId64, (int64_t)({value})) < 0) return false;')

	def print_parts(self, node):
		if not isinstance(node, ast.JoinedStr):
			return [self.value(node)]
		parts = []
		for part in node.values:
			if isinstance(part, ast.FormattedValue):
				if part.format_spec is not None or part.conversion not in (-1, ord("s")):
					raise Unsupported(part, "f-string formatting options aren't supported")
				part = part.value
			parts.append(self.value(part))
		return parts

	def print_call(self, node):
		if node.keywords or "print" in self.shadowed:
			raise Unsupported(node, "expected the built-in print without keywords")
		args = [self.print_parts(arg) for arg in node.args]
		for i, parts in enumerate(args):
			if i:
				self.write_text(text(" "))
			for part in parts:
				self.print_value(*part)
		self.write_text(text("\n"))
