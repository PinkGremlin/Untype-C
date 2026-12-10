import sysconfig
import subprocess
import shlex
from pathlib import Path

from frontend import BinaryFunction


C_OPS = dict(add=("+", "PyNumber_Add"), sub=("-", "PyNumber_Subtract"), mul=("*", "PyNumber_Multiply"))


def render_extension(fn: BinaryFunction) -> str:
    template = Path(__file__).with_name("extension.c.in").read_text("ascii")
    left, right = fn.params
    code = template.replace("@MODULE@", fn.module).replace("@FUNC@", fn.name)
    code = code.replace("@LEFT@", left).replace("@RIGHT@", right)
    symbol, boxed = C_OPS[fn.op]
    check = f"__builtin_{fn.op}_overflow"
    return code.replace("@OP@", symbol).replace("@CHECK@", check).replace("@BOXED@", boxed)


def build(fn: BinaryFunction, out: Path, *, emit_c: bool = False) -> Path:
    code = render_extension(fn)
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    target = out / (fn.module + suffix)
    cc = shlex.split(sysconfig.get_config_var("LDSHARED")) + ["-fPIC"]
    c_file = out / f"{fn.module}.c" if emit_c else None
    return link(code, target, cc, c_file)


def link(code, target, cc, c_file, ldflags=()):
    target.parent.mkdir(parents=True, exist_ok=True)
    if c_file is not None:
        c_file.write_text(code, encoding="ascii")
    cc = [*cc, "-O2", "-I", sysconfig.get_path("include")]
    cmd = [*cc, "-x", "c", "-", "-x", "none", "-o", str(target.resolve()), *ldflags]
    subprocess.run(cmd, input=code.encode("ascii"), check=True)
    return target
