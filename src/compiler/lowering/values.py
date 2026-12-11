import ast

from ..common import Unsupported, c_name
from .base import Lower
from .integers import CMP, INT, OPS
from .loops import range_runs



BOOL, TEXT = "bool", "untype_text"
FLOAT, TYPE = "double", "uint8_t"
BIG = "untype_int"

TYPE_NAMES = {INT: "int", BOOL: "bool", TEXT: "str", None: "NoneType", TYPE: "type", FLOAT: "float"}

# Supported string methods and their C helpers (see compiler/backend.py).
SEARCH_PARAMS = ("text", "start", "stop")
METHODS = {
	TEXT: {
		"startswith": ("affix", BOOL, SEARCH_PARAMS, "false", False),
		"endswith": ("affix", BOOL, SEARCH_PARAMS, "true", False),
		"removeprefix": ("remove_affix", TEXT, ("text",), "false", False),
		"removesuffix": ("remove_affix", TEXT, ("text",), "true", False),
		"find": ("find", INT, SEARCH_PARAMS, "false", False),
		"rfind": ("find", INT, SEARCH_PARAMS, "true", False),
		"index": ("find_required", INT, SEARCH_PARAMS, "false", True),
		"rindex": ("find_required", INT, SEARCH_PARAMS, "true", True),
		"count": ("count", INT, SEARCH_PARAMS, None, False),
		"replace": ("replace", TEXT, ("text", "text", "count"), None, True),
		"strip": ("strip", TEXT, ("chars",), "UNTYPE_LEFT | UNTYPE_RIGHT", False),
		"lstrip": ("strip", TEXT, ("chars",), "UNTYPE_LEFT", False),
		"rstrip": ("strip", TEXT, ("chars",), "UNTYPE_RIGHT", False),
		"isspace": ("isspace", BOOL, (), None, False),
		"isascii": ("isascii", BOOL, (), None, False),
	},
}


# String literals: escape UTF-8 bytes for the generated C source.
def text(value):
	raw = value.encode("utf-8")
	escaped = "".join(chr(b) if 32 <= b < 127 and b not in (34, 63, 92) else f"\\{b:03o}" for b in raw)
	return f'((untype_text){{"{escaped}", {len(raw)}, NULL}})'


class ScalarLowering(Lower):
	def __init__(self):
		super().__init__()
		self.types = {}

	# String locals and temporaries release their references at scope exit.
	def temp(self, c_type=INT, suffix=""):
		if c_type == TEXT:
			suffix = " UNTYPE_OWNED = {0}"
		if c_type == BIG:
			suffix = " UNTYPE_INT_OWNED = untype_int_new()"

		return super().temp(c_type, suffix)

	def local_declaration(self, name):
		if self.types[name] == BIG:
			return f"\tuntype_int {c_name(name)} UNTYPE_INT_OWNED = untype_int_new();"

		if self.types[name] == TEXT:
			return f"\tuntype_text {c_name(name)} UNTYPE_OWNED = {{0}};"
		return super().local_declaration(name)

	def assignment(self, name, value):
		if self.types[name] == BIG:
			return f"untype_int_set(&{c_name(name)}, &{value});"

		if self.types[name] == TEXT:
			return f"untype_text_set(&{c_name(name)}, {value});"
		return super().assignment(name, value)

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
		if self.bigints:
			out = self.big_operand(value, INT)
			self.store_value(target, out, BIG)
			return

		self.store_value(target, value, INT)

	def for_range(self, node):
		if not self.bigints:
			return super().for_range(node)
		call = node.iter
		if not isinstance(node.target, ast.Name):
			raise Unsupported(node.target, "expected one loop variable")
		if "range" in self.shadowed or "range" in self.program.module_names:
			raise Unsupported(call, "range is shadowed")
		if not 1 <= len(call.args) <= 3 or call.keywords:
			raise Unsupported(call, "range needs one to three positional arguments")
		bounds = []
		for arg in call.args:
			value, kind = self.value(arg)
			if kind not in (BIG, INT, BOOL):
				raise Unsupported(arg, "range needs integer arguments")
			value = self.big_operand(value, kind)
			slot = self.temp(BIG)
			self.emit(f"untype_int_set(&{slot}, &{value});")
			bounds.append(slot)
		if len(bounds) == 1:
			start = self.temp(BIG)
			stop = bounds[0]
		else:
			start, stop = bounds[:2]
		if len(bounds) == 3:
			step = bounds[2]
		else:
			step = self.temp(BIG)
			self.emit(f"mpz_set_ui({step}.value, 1);")
		self.emit(f"if (!mpz_sgn({step}.value)) return false;")
		index = self.temp(BIG)
		self.emit(f"untype_int_set(&{index}, &{start});")
		self.emit(f"for (; mpz_sgn({step}.value) > 0 ? mpz_cmp({index}.value, {stop}.value) < 0 : mpz_cmp({index}.value, {stop}.value) > 0; mpz_add({index}.value, {index}.value, {step}.value)) {{")
		before = self.locals.copy()
		loop = {"else": bool(node.orelse), "end": None}
		self.loops.append(loop)
		self.depth += 1
		self.store_value(node.target, index, BIG)
		self.block(node.body)
		self.depth -= 1
		self.loops.pop()
		self.emit("}")
		self.locals = before
		if range_runs(call.args):
			self.locals.add(node.target.id)
		return self.loop_else(node, loop)


	# String iteration holds a snapshot even if the source local changes.
	def for_loop(self, node):
		call = node.iter
		if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "range":
			return self.for_range(node)
		if not isinstance(node.target, ast.Name):
			raise Unsupported(node.target, "expected one loop variable")
		value, kind = self.value(call)
		if kind != TEXT:
			raise Unsupported(call, "for iteration needs a range or string")
		seq = self.temp(TEXT)
		self.emit(f"untype_text_set(&{seq}, {value});")
		pos = self.temp("size_t")
		next_pos = self.temp("size_t")
		self.emit(f"for ({pos} = 0; {pos} < {seq}.len; {pos} = {next_pos}) {{")
		before = self.locals.copy()
		loop = {"else": bool(node.orelse), "end": None}
		self.loops.append(loop)
		self.depth += 1
		self.emit(f"{next_pos} = {pos} + 1;")
		self.emit(f"while ({next_pos} < {seq}.len && !untype_text_start({seq}.data[{next_pos}])) ++{next_pos};")
		char = f"((untype_text){{{seq}.data + {pos}, {next_pos} - {pos}, {seq}.owner}})"
		self.store_value(node.target, char, TEXT)
		self.block(node.body)
		self.depth -= 1
		self.loops.pop()
		self.emit("}")
		self.locals = before
		return self.loop_else(node, loop)

	# String += uses the same concatenation path as string +.
	def augassign(self, stmt):
		if isinstance(stmt.target, ast.Name):
			kind = self.types.get(stmt.target.id)
			if kind == TEXT and isinstance(stmt.op, ast.Add):
				self.store_value(stmt.target, *self.add(stmt, stmt.target, stmt.value))
				return
			if kind == BIG and type(stmt.op) in OPS:
				left = self.value(stmt.target)
				right = self.value(stmt.value)
				self.store_value(stmt.target, *self.numeric(stmt, OPS[type(stmt.op)], left, right))
				return

			if kind == INT:
				super().augassign(stmt)
				return
		raise Unsupported(stmt, "augmented assignment needs an integer local or string +=")

	def value(self, node):
		integer = None
		if isinstance(node, ast.Constant) and type(node.value) is int:
			integer = node.value
		elif (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)
				and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int):
			integer = -node.operand.value
		if integer is not None and (self.bigints or not -(1 << 63) <= integer < 1 << 63):
			out = self.temp(BIG)
			self.emit(f'if (!untype_int_literal(&{out}, "{integer}")) return false;')
			return out, BIG

		if isinstance(node, ast.Name):
			if node.id not in self.locals:
				raise Unsupported(node, f"{node.id}: not a known local")
			return c_name(node.id), self.types[node.id]
		if isinstance(node, ast.Constant):
			# String literals become length-aware C text values.
			if type(node.value) is str:
				try:
					return text(node.value), TEXT
				except UnicodeEncodeError:
					raise Unsupported(node, "string does not encode as UTF-8") from None
			if type(node.value) is float:
				value = node.value.hex()
				if value in ("inf", "-inf", "nan"):
					raise Unsupported(node, "non-finite float literal")
				return value, FLOAT

			if type(node.value) is bool:
				return ("true" if node.value else "false"), BOOL
			if node.value is None:
				return "false", None
		if (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)
				and isinstance(node.operand, ast.Constant) and type(node.operand.value) is float):
			value, _ = self.value(node.operand)
			return f"-({value})", FLOAT

		if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
			if isinstance(node.operand, ast.Constant) and type(node.operand.value) is int:
				return self.literal(node, -node.operand.value), INT
			value, kind = self.value(node.operand)
			if self.bigints and kind in (INT, BOOL):
				value, kind = self.big_operand(value, kind), BIG

			if kind == BIG:
				out = self.temp(BIG)
				self.emit(f"mpz_neg({out}.value, {value}.value);")
				return out, BIG
			if kind in (INT, BOOL):
				return self.checked("sub", "INT64_C(0)", value), INT
			raise Unsupported(node, "negation needs an integer")
		if isinstance(node, ast.BinOp) and type(node.op) in OPS and not isinstance(node.op, ast.Add):
			left = self.value(node.left)
			right = self.value(node.right)
			return self.numeric(node, OPS[type(node.op)], left, right)

		if isinstance(node, ast.Call):
			if isinstance(node.func, ast.Name) and node.func.id == "print":
				self.print_call(node)
				return "false", None
			# Attribute calls, including string methods, use method dispatch.
			if isinstance(node.func, ast.Attribute):
				return self.method_call(node)
			return self.call(node)
		# F-strings are lowered as reusable string values.
		if isinstance(node, ast.JoinedStr):
			return self.fstring(node)
		if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
			return self.add(node, node.left, node.right)
		if isinstance(node, ast.Subscript):
			return self.subscript(node)
		if isinstance(node, ast.Compare) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
			return self.condition(node), BOOL
		return super().expr(node), INT

	def big_operand(self, value, kind):
		if kind == BIG:
			return value
		out = self.temp(BIG)
		self.emit(f"untype_int_from_i64(&{out}, {value});")
		return out

	def numeric(self, node, op, left, right):
		a, akind = left
		b, bkind = right
		if akind not in (INT, BOOL, BIG) or bkind not in (INT, BOOL, BIG):
			raise Unsupported(node, "expected integer operands")
		if not self.bigints and BIG not in (akind, bkind):
			return self.checked(op, a, b), INT
		a = self.big_operand(a, akind)
		b = self.big_operand(b, bkind)
		out = self.temp(BIG)
		call = f"untype_int_{op}(&{out}, &{a}, &{b})"
		self.emit(f"if (!{call}) return false;" if op in ("div", "mod") else f"{call};")
		return out, BIG


	# Addition: concatenate strings or use checked integer addition.
	def add(self, node, lhs, rhs):
		left, a = self.value(lhs)
		right, b = self.value(rhs)
		if a == b == TEXT:
			return self.join_text([left, right])
		if a in (INT, BOOL, BIG) and b in (INT, BOOL, BIG):
			return self.numeric(node, "add", (left, a), (right, b))
		raise Unsupported(node, "addition needs two strings or numeric values")



	def expr(self, node):
		value, kind = self.value(node)
		if kind == BIG:
			out = self.temp(INT)
			self.emit(f"if (!untype_int_to_i64(&{value}, &{out})) return false;")
			return out

		if kind not in (INT, BOOL):
			raise Unsupported(node, "expected an integer or boolean")
		return f"({value})" if kind == BOOL else value

	# String indexing and slices: stepped slices are not supported yet.
	def subscript(self, node):
		value, kind = self.value(node.value)
		if kind != TEXT:
			raise Unsupported(node, "subscript needs a string")
		index = node.slice
		if isinstance(index, ast.Slice):
			if index.step is not None:
				raise Unsupported(index.step, "explicit string slice steps are not supported")
			start = self.slice_bound(index.lower, "0")
			stop = self.slice_bound(index.upper, "INT64_MAX")
			return f"untype_text_slice({value}, {start}, {stop})", TEXT
		offset = self.expr(index)
		return self.checked_value("untype_text_index", (value, offset), TEXT)

	def slice_bound(self, node, default):
		if node is None:
			return default
		value, kind = self.value(node)
		if kind is None:
			return default
		if kind == BIG:
			return f"untype_int_clamp_i64(&{value})"

		if kind not in (INT, BOOL):
			raise Unsupported(node, "string slice bounds need integers or None")
		return value

	# String comparisons: membership, equality, and ordering.
	def compare(self, node):
		if len(node.ops) != 1:
			raise Unsupported(node, "expected a single value comparison")
		operator = type(node.ops[0])
		op = CMP.get(operator)
		if op is None and operator not in (ast.In, ast.NotIn):
			raise Unsupported(node, "unsupported value comparison")
		left, a = self.value(node.left)
		right, b = self.value(node.comparators[0])
		if BIG in (a, b):
			if a in (BIG, INT, BOOL) and b in (BIG, INT, BOOL) and op:
				left = self.big_operand(left, a)
				right = self.big_operand(right, b)
				return f"mpz_cmp({left}.value, {right}.value) {op} 0"
			if FLOAT not in (a, b) and op in ("==", "!="):
				return "true" if op == "!=" else "false"

			raise Unsupported(node, "big integer comparison needs integer operands")


		if operator in (ast.In, ast.NotIn):
			if a != TEXT or b != TEXT:
				raise Unsupported(node, "membership needs two strings")
			contains = f"untype_text_contains({right}, {left})"
			return contains if operator is ast.In else "!" + contains
		if a == b == FLOAT:
			return f"({left}) {op} ({right})"
		if (a == FLOAT and b in (INT, BOOL)) or (b == FLOAT and a in (INT, BOOL)):
			raise Unsupported(node, "mixed float and integer comparison is not supported")

		if a in (INT, BOOL) and b in (INT, BOOL):
			return f"({left}) {op} ({right})"
		if a == b == TYPE and op in ("==", "!="):
			return f"({left}) {op} ({right})"

		if a == b == TEXT:
			if op in ("==", "!="):
				equal = f"untype_equal({left}, {right})"
				return equal if op == "==" else "!" + equal
			return f"untype_text_order({left}, {right}) {op} 0"
		if op not in ("==", "!="):
			raise Unsupported(node, "ordering needs two strings or numeric values")
		return "true" if (a == b) == (op == "==") else "false"

	# String truth tests use the byte length; empty text is false.
	def condition(self, node):
		if isinstance(node, ast.Compare):
			return self.compare(node)
		if isinstance(node, ast.BoolOp) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
			return super().condition(node)
		value, kind = self.value(node)
		if kind == BIG:
			return f"mpz_sgn({value}.value) != 0"

		if kind == TEXT:
			return f"{value}.len != 0"
		return f"({value}) != 0"

	# String output: emit a length-aware write through the C runtime.
	def write_text(self, value):
		self.emit(f"if (!untype_write({value})) return false;")

	# String conversion: render supported scalars for print and f-strings.
	def display(self, value, kind, node):
		if kind == BIG:
			return self.checked_value("untype_int_text", ("&" + value,), TEXT)[0]

		if kind == TYPE:
			shown = text("<class 'type'>")
			for index, name in reversed(list(enumerate(TYPE_NAMES.values(), 1))):
				label = text("<class '" + name + "'>")
				shown = f"(({value}) == {index} ? {label} : {shown})"
			return shown

		if kind == TEXT:
			return value
		if kind == BOOL:
			return f"({value}) ? {text('True')} : {text('False')}"
		if kind is None:
			return text("None")
		if kind == FLOAT:
			raise Unsupported(node, "float formatting is not supported")

		buffer = self.temp("char", "[UNTYPE_NUMBER_CAP]")
		out, _ = self.checked_value("untype_text_number", (value, buffer), TEXT)
		return out

	# Method calls: select a handler from METHODS and lower its arguments.
	def method_call(self, node):
		value, kind = self.value(node.func.value)
		name = node.func.attr
		signature = METHODS.get(kind, {}).get(name)
		if signature is None:
			raise Unsupported(node, f"{name}: method is not supported for this receiver")
		helper, result, params, flag, checked = signature
		supplied = list(node.args)
		if node.keywords:
			if (len(node.keywords) != 1 or node.keywords[0].arg != "count"
					or params[-1:] != ("count",) or len(supplied) != len(params) - 1):
				raise Unsupported(node, f"{name}: unsupported keyword arguments")
			supplied.append(node.keywords[0].value)
		required = params.count("text")
		if not required <= len(supplied) <= len(params):
			raise Unsupported(node, f"{name}: expected {required} to {len(params)} arguments")
		args = [value]
		for i, param in enumerate(params):
			arg = supplied[i] if i < len(supplied) else None
			args.append(self.method_argument(name, param, arg))
		if flag is not None:
			args.append(flag)
		helper = f"{kind}_{helper}"
		if checked:
			value, _ = self.checked_value(helper, args, result)
		else:
			value = f"{helper}({', '.join(args)})"
		if self.bigints and result == INT:
			return self.big_operand(value, INT), BIG
		return value, result


	def method_argument(self, name, param, arg):
		if param == "start":
			return self.slice_bound(arg, "0")
		if param == "stop":
			return self.slice_bound(arg, "INT64_MAX")
		if param == "count":
			return "-1" if arg is None else self.expr(arg)
		value, kind = self.value(arg) if arg is not None else ("", None)
		if param == "chars" and kind is None:
			return "((untype_text){0})"
		if kind != TEXT:
			raise Unsupported(arg, f"{name}: expected a string argument")
		return value

	def checked_value(self, helper, args, kind):
		out = self.temp(kind)
		params = ", ".join([*args, "&" + out])
		self.emit(f"if (!{helper}({params})) return false;")
		return out, kind

	# String construction: join text parts into an owned runtime value.
	def join_text(self, parts):
		if not parts:
			return text(""), TEXT
		items = f"(untype_text[]){{{', '.join(parts)}}}"
		return self.checked_value("untype_text_join", (items, str(len(parts))), TEXT)

	# F-strings: lower each supported field, then join the parts.
	def fstring(self, node):
		parts = []
		for part in node.values:
			if isinstance(part, ast.FormattedValue):
				if part.format_spec is not None or part.conversion not in (-1, ord("s")):
					raise Unsupported(part, "f-string format specs and conversions other than !s are not supported")
				part = part.value
			parts.append(self.display(*self.value(part), part))
		return self.join_text(parts)

	# Printing: write supported scalar values and string results to stdout.
	def print_call(self, node):
		if node.keywords or "print" in self.shadowed:
			raise Unsupported(node, "expected the built-in print without keywords")
		args = [self.value(arg) for arg in node.args]
		for i, arg in enumerate(args):
			if i:
				self.write_text(text(" "))
			self.write_text(self.display(*arg, node))
		self.write_text(text("\n"))
