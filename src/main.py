import argparse
import subprocess
from pathlib import Path

from backend import build
from frontend import parse
from executable import build_executable


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path, default=Path("build"))
    parser.add_argument("--extension", action="store_true", help="build a Python extension")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--emit-c", action="store_true", help="keep generated C")
    mode.add_argument("--dump-ir", action="store_true", help="print IR without compiling")
    args = parser.parse_args()

    try:
        if args.dump_ir:
            print(parse(args.source).dump())
            return
        if args.extension:
            print(build(parse(args.source), args.o, emit_c=args.emit_c))
            return
        print(build_executable(args.source, args.o, emit_c=args.emit_c))
    except (OSError, SyntaxError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"untype: {exc}\n")


if __name__ == "__main__":
    main()
