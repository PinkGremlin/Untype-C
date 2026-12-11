import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def test_typed_calls(self):
		self.source.write_text("""\
def keep(value):
    return value


def main():
    label = hello()
    print(f"result: {keep(label)}", keep(7), keep(True), keep("a\\x00b"))


def hello(name="God"):
    if name == "God":
        print("Hello", name, "!!")
    return name


main()
hello(name="god")
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)
		c = exe.with_suffix(".c").read_text()
		defs = [line for line in c.splitlines() if not line.endswith(";")]
		self.assertEqual(sum(line.startswith("static bool untype_v_keep_") for line in defs), 3)
		self.assertNotIn("Python.h", c)
