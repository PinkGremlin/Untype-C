import ast
import ctypes
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from os import urandom
from pathlib import Path
from tempfile import TemporaryDirectory
from types import CodeType, ModuleType

from compiler.common import c_name


I64 = ctypes.c_int64
INT = int
TYPE = type
DICT = dict
RANGE = range
GETFRAME = getattr(sys, "_getframe", None)


def guarded(fn, argc, needs_range):
	fn.argtypes = [I64] * argc + [ctypes.POINTER(I64)]
	fn.restype = ctypes.c_bool

	def call(*args):
		if sys.gettrace() is not None or sys.getprofile() is not None:
			return None
		for arg in args:
			if TYPE(arg) is not INT or not -(1 << 63) <= arg < 1 << 63:
				return None

		if needs_range:
			try:
				frame = GETFRAME(1)
			except Exception:
				return None
			globs, builtins = frame.f_globals, frame.f_builtins
			del frame
			if TYPE(globs) is not DICT or TYPE(builtins) is not DICT:
				return None
			if globs.get("range", builtins.get("range")) is not RANGE:
				return None

		out = I64()
		if fn(*args, ctypes.byref(out)):
			# Outside the small-int cache, boxing can change identity.
			if -5 <= out.value <= 256:
				return out.value

	return call


def insert_probe(fn, marker):
	probe = ast.parse("hook = None\nresult = hook()\nif result is not None:\n\treturn result").body
	for stmt in probe:
		for node in ast.walk(stmt):
			if isinstance(node, ast.Name):
				node.id = f"<untype {node.id}>"

	probe[0].value = ast.Constant(marker)
	params = fn.args.posonlyargs + fn.args.args
	probe[1].value.args = [ast.Name(p.arg, ast.Load()) for p in params]
	index = int(ast.get_docstring(fn, clean=False) is not None)
	first = fn.body[index]
	for stmt in probe:
		for node in ast.walk(stmt):
			ast.copy_location(node, first)
	fn.body[index:index] = probe
	return len(params)


def bind(tree, filename, native, lib):
	marker = urandom(24)
	calls = {}
	for name, fn in native.items():
		argc = insert_probe(fn, marker)
		needs_range = any(isinstance(node, ast.For) for node in ast.walk(fn))
		calls[name] = guarded(getattr(lib, "untype_" + c_name(name)), argc, needs_range)

	program = compile(tree, filename, "exec", dont_inherit=True)
	# Keep the native call out of the script's globals and preserve its signature.
	consts = []
	for const in program.co_consts:
		if isinstance(const, CodeType) and const.co_name in calls:
			values = tuple(calls[const.co_name] if v == marker else v for v in const.co_consts)
			const = const.replace(co_consts=values)
		consts.append(const)
	return program.replace(co_consts=tuple(consts))


def build(code):
	with TemporaryDirectory() as tmp:
		so = Path(tmp) / "native.so"
		cmd = ["cc", "-std=c11", "-O2", "-fPIC", "-shared", "-x", "c", "-", "-o", so]
		subprocess.run(cmd, input=code, text=True, check=True)
		return ctypes.CDLL(str(so))


def run(path, tree, code, native, args):
	filename = str(path.absolute())
	program = compile(tree, filename, "exec", dont_inherit=True)
	if native and sys.implementation.name == "cpython":
		try:
			lib = build(code)
		except (OSError, subprocess.CalledProcessError) as exc:
			print(f"untype: native build failed; running Python: {exc}", file=sys.stderr)
		else:
			program = bind(tree, filename, native, lib)

	main = ModuleType("__main__")
	main.__file__ = filename
	main.__loader__ = SourceFileLoader("__main__", filename)
	sys.modules["__main__"] = main
	sys.argv = [str(path), *args]
	if not getattr(sys.flags, "safe_path", False):
		sys.path[:1] = [str(path.resolve().parent)]
	exec(program, main.__dict__)
