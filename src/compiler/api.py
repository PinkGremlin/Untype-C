import ast

from .backend import HEADER
from .common import Unsupported, assigned_names, without_docstring
from .lowering.base import Lower
from .lowering.calls import RESERVED, FunctionLowering, Program


MAIN_TEST = ast.dump(ast.parse('__name__ == "__main__"', mode="eval").body)


def compile_script(tree):
	body = without_docstring(tree)
	if all(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in body):
		return None

	module_names, assigned = set(), set()
	for node in body:
		if isinstance(node, ast.FunctionDef):
			module_names.add(node.name)
		else:
			names = assigned_names(node)
			if names & RESERVED:
				raise Unsupported(node, "assignment to a reserved script name")
			assigned.update(names)
	program = Program(module_names | assigned)
	entry = FunctionLowering(program)
	entry.shadowed = assigned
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
