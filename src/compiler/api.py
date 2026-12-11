import ast

from .backend import HEADER
from .common import Unsupported, assigned_names, c_name, without_docstring
from .lowering.base import Lower
from .lowering.calls import RESERVED, FunctionLowering, Program
from .lowering.values import BIG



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
	program = Program(module_names | assigned, True)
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

def compile_big_functions(tree, legacy):
	body = without_docstring(tree)
	funcs = [node for node in body if isinstance(node, ast.FunctionDef)]
	names = [node.name for node in body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
	assigned = set()
	for node in body:
		if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			assigned.update(assigned_names(node))
	program = Program(set(names) | assigned, True, "untype_big_impl_")
	for fn in funcs:
		if names.count(fn.name) != 1:
			continue
		try:
			program.define(fn, assigned)
		except Unsupported:
			continue
	wrappers = []
	exported = set()
	for fn in funcs:
		if fn.name not in program.funcs:
			continue
		_, params = program.funcs[fn.name]
		state = program.serial, program.variants.copy(), len(program.code), program.trials
		try:
			label, kind = program.specialize(fn.name, (BIG,) * len(params), fn)
			if kind != BIG:
				raise Unsupported(fn, "expected integer return")
		except Unsupported:
			program.serial, program.variants, count, program.trials = state
			del program.code[count:]
			del program.prototypes[count:]
			continue
		args = [f"const untype_int *a{i}" for i in range(len(params))]
		args.append("untype_int *out")
		values = ["0"] + [f"*a{i}" for i in range(len(params))] + ["out"]
		head = f"bool untype_big_{c_name(fn.name)}({', '.join(args)})"
		wrappers.append(head + "\n{\n\treturn " + label + "(" + ", ".join(values) + ");\n}")
		exported.add(fn.name)
	if not wrappers:
		return legacy, exported
	parts = [HEADER, legacy, "\n".join(program.prototypes), *program.code, *wrappers]
	return "\n\n".join(parts) + "\n", exported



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
