import ast

from frontend import Lower, Unsupported, c_name


MAIN_TEST = ast.dump(ast.parse('__name__ == "__main__"', mode="eval").body)


class ScriptLower(Lower):
	def __init__(self, funcs=None):
		super().__init__()
		self.funcs = funcs if funcs is not None else {}
		self.shadowed = set()

	def missing_return(self, fn):
		self.emit("*out = 0;")
		self.emit("return true;")

	def function(self, fn):
		params = fn.args.posonlyargs + fn.args.args
		if fn.returns or any(p.annotation for p in params) or getattr(fn, "type_params", ()):
			raise Unsupported(fn, "annotations in standalone functions")
		self.shadowed = {p.arg for p in params}
		self.shadowed.update(n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
		return super().function(fn)

	def call(self, node, discard=False):
		if not isinstance(node.func, ast.Name) or node.keywords:
			raise Unsupported(node, "expected a plain positional call")
		name = node.func.id
		if name not in self.funcs or name in self.shadowed:
			raise Unsupported(node, f"{name}: not a known script function")
		argc, returns_int = self.funcs[name]
		if argc != len(node.args) or (not discard and not returns_int):
			raise Unsupported(node, f"{name}: unsupported call")
		args = [self.expr(arg) for arg in node.args]
		out = self.temp()
		args.append("&" + out)
		self.emit(f"if (!untype_{c_name(name)}({', '.join(args)})) return false;")
		return out

	def expr(self, node):
		if isinstance(node, ast.Call):
			return self.call(node)
		return super().expr(node)

	def write_text(self, value):
		raw = value.encode("utf-8")
		text = "".join(chr(b) if 32 <= b < 127 and b not in (34, 63, 92) else f"\\{b:03o}" for b in raw)
		self.emit(f'if (fwrite("{text}", 1, {len(raw)}, stdout) != {len(raw)}) return false;')

	def print_call(self, node):
		if node.keywords or "print" in self.shadowed:
			raise Unsupported(node, "expected the built-in print without keywords")
		args = []
		for arg in node.args:
			if isinstance(arg, ast.Constant) and type(arg.value) in (str, bool, type(None)):
				args.append((True, str(arg.value)))
			else:
				args.append((False, self.expr(arg)))
		for i, (text, arg) in enumerate(args):
			if i:
				self.write_text(" ")
			if text:
				self.write_text(arg)
			else:
				self.emit(f'if (printf("%" PRId64, (int64_t)({arg})) < 0) return false;')
		self.write_text("\n")

	def statement(self, stmt):
		if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
			return super().statement(stmt)
		call = stmt.value
		if isinstance(call.func, ast.Name) and call.func.id == "print":
			self.print_call(call)
		else:
			self.call(call, discard=True)
		return False


def compile_script(tree):
	body = tree.body[1:] if ast.get_docstring(tree, clean=False) is not None else tree.body
	if all(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in body):
		return None

	code = ["#include <stdbool.h>\n#include <inttypes.h>\n#include <stdio.h>"]
	funcs = {}
	entry = ScriptLower(funcs)
	for node in body:
		if isinstance(node, ast.FunctionDef):
			if node.name in funcs or node.name in ("print", "__name__"):
				raise Unsupported(node, f"{node.name}: redefined script name")
			lower = ScriptLower()
			code.append(lower.function(node))
			funcs[node.name] = len(lower.params), lower.returns_int
			continue
		items = [node]
		if isinstance(node, ast.If) and ast.dump(node.test) == MAIN_TEST:
			items = node.body
		for item in items:
			if not isinstance(item, (ast.Expr, ast.Pass)):
				raise Unsupported(item, "expected a top-level call")
			entry.statement(item)

	code.append("\n".join(["static bool untype_script(void)", "{", *entry.lines, "\treturn true;", "}"]))
	code.append("""
int main(void)
{
	if (untype_script() && fflush(stdout) != EOF) return 0;
	fputs("untype: native execution failed\\n", stderr);
	return 1;
}""".lstrip())
	return "\n\n".join(code) + "\n"
