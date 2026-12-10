import ast
import marshal
import shlex
import sysconfig
from json import dumps
from pathlib import Path

from backend import link, render_extension
from frontend import lower, parse_module


def specialize(tree: ast.Module) -> tuple[str, str]:
    module = "_untype_native"
    for i, node in enumerate(tree.body):
        if not isinstance(node, ast.FunctionDef):
            continue
        try:
            fn = lower(node, module)
        except ValueError:
            continue
        replacement = ast.ImportFrom(module, [ast.alias(fn.name)], 0)
        tree.body[i] = ast.copy_location(replacement, node)
        register = f"if (PyImport_AppendInittab(\"{module}\", PyInit_{module}) < 0) return 1;"
        return render_extension(fn), register
    return "", ""


def build_executable(source: Path, out: Path, *, emit_c: bool = False) -> Path:
    tree = parse_module(source)
    native, register = specialize(tree)
    path = source.resolve()
    code = compile(ast.fix_missing_locations(tree), str(path), "exec", dont_inherit=True)
    payload = marshal.dumps(code).hex()
    startup = f"__file__ = {ascii(str(path))}\n"
    startup += f"__import__('sys').argv[0] = {ascii(str(source))}\n"
    startup += "if not getattr(__import__('sys').flags, 'safe_path', False):\n"
    startup += f"    __import__('sys').path[:1] = [{ascii(str(path.parent))}]\n"
    startup += f"exec(__import__('marshal').loads(bytes.fromhex('{payload}')))"
    literals = "\n    ".join(dumps(startup[i:i + 80]) for i in range(0, len(startup), 80))

    template = Path(__file__).with_name("executable.c.in").read_text("ascii")
    body = template.replace("@REGISTER@", register).replace("@COMMAND@", literals)
    target = out / source.stem
    c_file = target.with_name(target.name + ".c") if emit_c else None
    if path == target.resolve() or (c_file and path == c_file.resolve()):
        raise ValueError("output would overwrite the input")

    get = sysconfig.get_config_var
    cc = shlex.split(get("CC"))
    libdir = get("LIBDIR")
    version = get("LDVERSION") or get("VERSION")
    ldflags = [f"-L{libdir}", f"-Wl,-rpath,{libdir}", f"-lpython{version}"]
    for key in ("LINKFORSHARED", "LIBS", "SYSLIBS"):
        ldflags.extend(shlex.split(get(key) or ""))
    return link(native + body, target, cc, c_file, ldflags)
