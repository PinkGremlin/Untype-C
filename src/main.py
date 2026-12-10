import argparse
import subprocess
import sys
from pathlib import Path

from frontend import Unsupported, translate
from script import compile_script


def output(source, target):
	if target.resolve() == source.resolve():
		raise ValueError("output would overwrite the source")
	return target


def emit(source, out, code, executable):
	c = output(source, out / (source.stem + ".c"))
	out.mkdir(parents=True, exist_ok=True)
	c.write_text(code, encoding="ascii")
	if not executable:
		return c
	target = output(source, out / source.stem)
	subprocess.run(["cc", "-std=c11", "-O2", c, "-o", target], check=True)
	return target


def script_c(source, tree, strict):
	try:
		return compile_script(tree)
	except Unsupported as exc:
		node = exc.node
		note = f"{source}:{node.lineno}:{node.col_offset + 1}: script: {exc}"
		if strict:
			raise ValueError(note) from None
		print(note, file=sys.stderr)


def main():
	parser = argparse.ArgumentParser(description="Translate a subset of Python to C")
	parser.add_argument("source", type=Path)
	parser.add_argument("-o", type=Path, default=Path("build"), help="output directory")
	mode = parser.add_mutually_exclusive_group()
	mode.add_argument("--run", action="store_true", help="run with guarded native calls")
	mode.add_argument("--exe", action="store_true", help="build a standalone executable")
	argv = sys.argv[1:]
	script_args = []
	if "--" in argv:
		i = argv.index("--")
		argv, script_args = argv[:i], argv[i + 1:]
	args = parser.parse_args(argv)
	if script_args and not args.run:
		parser.error("script arguments require --run")

	try:
		tree, code, native, skipped = translate(args.source)
		if not args.run:
			script = script_c(args.source, tree, args.exe)
			if script is not None:
				print(emit(args.source, args.o, script, args.exe))
				return
			if args.exe:
				raise ValueError("no standalone script entry")
		for note in skipped:
			print(note, file=sys.stderr)
		if not args.run:
			if not native:
				raise ValueError("no functions could be translated")
			print(emit(args.source, args.o, code, False))
			return
	except (OSError, SyntaxError, ValueError, subprocess.CalledProcessError) as exc:
		parser.exit(1, f"untype: {exc}\n")

	from runner import run

	run(args.source, tree, code, native, script_args)


if __name__ == "__main__":
	main()
