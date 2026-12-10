import argparse
import subprocess
from pathlib import Path

from backend import build
from frontend import parse


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path, default=Path("build"))
    parser.add_argument("--dump-ir", action="store_true", help="print IR without compiling")
    args = parser.parse_args()

    try:
        fn = parse(args.source)
        print(fn.dump() if args.dump_ir else build(fn, args.o))
    except (OSError, SyntaxError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"untype: {exc}\n")


if __name__ == "__main__":
    main()
