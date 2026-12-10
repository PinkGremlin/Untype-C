import sysconfig
import subprocess
import shlex
from pathlib import Path

from frontend import BinaryFunction


C_OPS = dict(add=("+", "PyNumber_Add"), sub=("-", "PyNumber_Subtract"), mul=("*", "PyNumber_Multiply"))


def build(fn: BinaryFunction, out: Path) -> Path:
    template = Path(__file__).with_name("extension.c.in").read_text("ascii")
    left, right = fn.params
    code = template.replace("@MODULE@", fn.module).replace("@FUNC@", fn.name)
    code = code.replace("@LEFT@", left).replace("@RIGHT@", right)
    symbol, boxed = C_OPS[fn.op]
    check = f"__builtin_{fn.op}_overflow"
    code = code.replace("@OP@", symbol).replace("@CHECK@", check).replace("@BOXED@", boxed)

    out.mkdir(parents=True, exist_ok=True)
    c_file = out / f"{fn.module}.c"
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    lib = out / (fn.module + suffix)
    c_file.write_text(code, encoding="ascii")

    cc = shlex.split(sysconfig.get_config_var("LDSHARED"))
    cc += ["-O2", "-fPIC", "-I", sysconfig.get_path("include")]
    subprocess.run([*cc, str(c_file.resolve()), "-o", str(lib.resolve())], check=True)
    return lib
