import argparse
import sys
from pathlib import Path

from frontend import translate


def main():
	parser = argparse.ArgumentParser(description="Translate a subset of Python to C")
	parser.add_argument("source", type=Path)
	parser.add_argument("-o", type=Path, default=Path("build"), help="C output directory")
	args = parser.parse_args()

	try:
		_, code, native, skipped = translate(args.source)
		for note in skipped:
			print(note, file=sys.stderr)
		if not native:
			raise ValueError("no functions could be translated")
		target = args.o / (args.source.stem + ".c")
		if target.resolve() == args.source.resolve():
			raise ValueError("output would overwrite the source")
		args.o.mkdir(parents=True, exist_ok=True)
		target.write_text(code, encoding="ascii")
	except (OSError, SyntaxError, ValueError) as exc:
		parser.exit(1, f"untype: {exc}\n")

	print(target)


if __name__ == "__main__":
	main()
