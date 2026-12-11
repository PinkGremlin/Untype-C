import ast

from frontend import CMP, Lower, Unsupported, assigned_names, c_name


MAIN_TEST = ast.dump(ast.parse('__name__ == "__main__"', mode="eval").body)
INT, BOOL, TEXT = "int64_t", "bool", "untype_text"
RESERVED = {"print", "range", "__name__", "__builtins__"}


def text(value):
	raw = value.encode("utf-8")
	escaped = "".join(chr(b) if 32 <= b < 127 and b not in (34, 63, 92) else f"\\{b:03o}" for b in raw)
	return f'((untype_text){{"{escaped}", {len(raw)}}})'


class ScriptLower(Lower):
	def __init__(self, program):
		super().__init__()
		self.program = program
		self.types = {}
		self.shadowed = set()
		self.results = set()
		self.call_depth = "0"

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

	def loop_target(self, target, value):
		self.store_value(target, value, INT)

	def store_value(self, target, value, kind):
		name = target.id
		if name in self.types and self.types[name] != kind:
			raise Unsupported(target, f"{name}: changes type")
		self.types[name] = kind
		self.store(name, value)

	def finish(self, node, value, kind):
		self.results.add(kind)
		if len(self.results) > 1:
			raise Unsupported(node, "return paths have different types")
		if kind is not None:
			self.emit(f"*out = {value};")
		self.emit("return true;")

	def statement(self, stmt):
		if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
			self.store_value(stmt.targets[0], *self.value(stmt.value))
		elif isinstance(stmt, ast.AugAssign):
			if not isinstance(stmt.target, ast.Name) or self.types.get(stmt.target.id) != INT:
				raise Unsupported(stmt, "augmented assignment needs an integer local")
			return super().statement(stmt)
		elif isinstance(stmt, ast.Return):
			if stmt.value is None:
				self.finish(stmt, "false", None)
			else:
				self.finish(stmt, *self.value(stmt.value))
			return True
		elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
			self.value(stmt.value)
		else:
			return super().statement(stmt)
		return False

	def body(self, head):
		decls = [f"\t{self.types[name] or BOOL} {c_name(name)};" for name in self.slots]
		return "\n".join([head, "{", *decls, *self.lines, "}"])

	def function(self, fn, label, params, kinds):
		self.call_depth = "untype_depth + 1"
		self.emit("if (!untype_check_depth(untype_depth)) return false;")
		self.types.update(zip(params, kinds))
		self.params = set(params)
		self.locals = set(params)
		self.shadowed = self.params | assigned_names(fn)
		body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
		if not self.block(body):
			self.finish(fn, "false", None)
		kind = next(iter(self.results))
		sig = ["unsigned untype_depth"]
		sig += [f"{self.types[p] or BOOL} {c_name(p)}" for p in params]
		if kind is not None:
			sig.append(f"{kind} *out")
		head = f"static bool {label}({', '.join(sig)})"
		return head, self.body(head), kind

	def call(self, node):
		if not isinstance(node.func, ast.Name):
			raise Unsupported(node, "expected a named function")
		name = node.func.id
		if name in self.shadowed or name not in self.program.funcs:
			raise Unsupported(node, f"{name}: not a known script function")
		fn, params = self.program.funcs[name]
		if len(node.args) > len(params):
			raise Unsupported(node, f"{name}: too many arguments")
		args = {p: self.value(arg) for p, arg in zip(params, node.args)}
		keywords = params[len(fn.args.posonlyargs):]
		for kw in node.keywords:
			if kw.arg not in keywords or kw.arg in args:
				raise Unsupported(kw, f"{name}: invalid keyword argument")
			args[kw.arg] = self.value(kw.value)
		defaults = fn.args.defaults
		for p, default in zip(params[len(params) - len(defaults):], defaults):
			if p not in args:
				args[p] = self.value(default)
		if len(args) != len(params):
			raise Unsupported(node, f"{name}: missing argument")
		values = [self.call_depth] + [args[p][0] for p in params]
		kinds = tuple(args[p][1] for p in params)
		label, kind = self.program.specialize(name, kinds, node)
		out = "false"
		if kind is not None:
			out = self.temp(kind)
			values.append("&" + out)
		self.emit(f"if (!{label}({', '.join(values)})) return false;")
		return out, kind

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


UNKNOWN = object()


class NeedResult(Exception):
	def __init__(self, name):
		self.name = name


class Program:
	def __init__(self):
		self.funcs = {}
		self.variants = {}
		self.active = {}
		self.code = []
		self.prototypes = []
		self.serial = 0
		self.trials = 0

	def define(self, fn, shadowed):
		if fn.name in RESERVED or fn.name in self.funcs or fn.name in shadowed:
			raise Unsupported(fn, f"{fn.name}: redefined script name")
		args = fn.args
		params = args.posonlyargs + args.args
		if fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs:
			raise Unsupported(fn, "expected plain parameters without decorators")
		if fn.returns or any(p.annotation for p in params) or getattr(fn, "type_params", ()):
			raise Unsupported(fn, "annotations in standalone functions")
		for default in args.defaults:
			if not isinstance(default, ast.Constant):
				raise Unsupported(default, "expected a literal default")
		self.funcs[fn.name] = fn, [p.arg for p in params]

	def specialize(self, name, kinds, site):
		key = name, kinds
		if key in self.variants:
			return self.variants[key]
		if name in self.active:
			args, label, guess = self.active[name]
			if args != kinds:
				raise Unsupported(site, f"{name}: recursive argument types changed")
			if guess is UNKNOWN:
				raise NeedResult(name)
			return label, guess
		if len(self.active) >= 48 or self.serial >= 256:
			raise Unsupported(site, "script specialization limit reached")

		fn, params = self.funcs[name]
		label = f"untype_{c_name(name)}_{self.serial}"
		self.serial += 1
		serial, variants, count = self.serial, self.variants.copy(), len(self.code)
		failure = None
		try:
			for guess in (UNKNOWN, INT, BOOL, TEXT, None):
				if guess is not UNKNOWN:
					self.trials += 1
					if self.trials > 64:
						raise Unsupported(site, "recursive type inference limit reached")
					# Discard callees compiled with the previous return type.
					self.serial = serial
					self.variants = variants.copy()
					del self.code[count:]
					del self.prototypes[count:]
				self.active[name] = kinds, label, guess
				try:
					head, code, kind = ScriptLower(self).function(fn, label, params, kinds)
				except NeedResult as exc:
					if exc.name != name:
						raise
					continue
				except Unsupported as exc:
					if guess is UNKNOWN:
						raise
					failure = failure or exc
					continue
				if guess is UNKNOWN or kind == guess:
					self.prototypes.append(head + ";")
					self.code.append(code)
					self.variants[key] = label, kind
					return label, kind
		finally:
			del self.active[name]

		where = failure.node if failure else site
		detail = f": {failure}" if failure else ""
		raise Unsupported(where, f"{name}: could not infer recursive return type{detail}")



HEADER = """\
#include <stdbool.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

static inline bool untype_check_depth(unsigned depth)
{
	if (depth < 256) return true;
	fputs("untype: recursion depth limit exceeded\\n", stderr);
	return false;
}

typedef struct {
	const char *data;
	size_t len;
} untype_text;

static inline bool untype_write(untype_text value)
{
	return fwrite(value.data, 1, value.len, stdout) == value.len;
}

static inline bool untype_equal(untype_text a, untype_text b)
{
	return a.len == b.len && memcmp(a.data, b.data, a.len) == 0;
}"""


def compile_script(tree):
	body = tree.body[1:] if ast.get_docstring(tree, clean=False) is not None else tree.body
	if all(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in body):
		return None

	program = Program()
	entry = ScriptLower(program)
	for node in body:
		if not isinstance(node, ast.FunctionDef):
			names = assigned_names(node)
			if names & RESERVED:
				raise Unsupported(node, "assignment to a reserved script name")
			entry.shadowed.update(names)
	for node in body:
		if isinstance(node, ast.FunctionDef):
			program.define(node, entry.shadowed)
		elif isinstance(node, ast.If) and ast.dump(node.test) == MAIN_TEST:
			entry.block(node.body)
		else:
			entry.statement(node)

	entry.emit("return true;")
	code = [HEADER]
	if program.prototypes:
		code.append("\n".join(program.prototypes))
	code.extend(program.code)
	code.append(entry.body("static bool untype_script(void)"))
	code.append("""
int main(void)
{
	if (untype_script() && fflush(stdout) != EOF) return 0;
	fputs("untype: native execution failed\\n", stderr);
	return 1;
}""".lstrip())
	return "\n\n".join(code) + "\n"
