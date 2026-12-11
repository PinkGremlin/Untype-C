import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def test_basic_script(self):
		self.source.write_text("""\
def calc(n):
    if n < 0 or n * 2 > 8:
        value = n % 3
    elif not n:
        return 0
    else:
        value = n // -3
    value += 2
    return value


def greet():
    print('hello "world" \\u263a', True)


if __name__ == "__main__":
    greet()
    print(calc(-9223372036854775808), calc(-2), calc(0), calc(4), calc(7))
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "-o", self.root]
		c = Path(subprocess.check_output(cmd, text=True).strip())
		text = c.read_text()
		self.assertIn("int main(void)", text)
		self.assertNotIn("Python.h", text)
		exe = Path(subprocess.check_output([*cmd, "--exe"], text=True).strip())
		self.assertEqual(exe.read_bytes()[:4], b"\x7fELF")
		self.source.unlink()
		self.assertEqual(subprocess.check_output([exe]), want)

	def test_branch_needs_assignment(self):
		res = self.translate("def f(flag):\n\tif flag:\n\t\tx = 5\n\treturn x\n")
		self.assertEqual(res.returncode, 1)
		self.assertIn("x: not a known integer local", res.stderr)

	def test_script_rejects_unsupported_calls(self):
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		cases = [
			("def f(x):\n\treturn f('text')\nf(1)\n", "recursive argument types changed"),
			("def f(x):\n\treturn x + 1\nprint(f('text'))\n", "addition needs two strings or numeric values"),
			("f(2)\ndef f(x):\n\treturn x\n", "not a known script function"),
		]
		for source, note in cases:
			with self.subTest(note=note):
				self.source.write_text(source)
				res = subprocess.run(cmd, capture_output=True, text=True)
				self.assertNotEqual(res.returncode, 0)
				self.assertIn(note, res.stderr)
				self.assertFalse(self.source.with_suffix("").exists())
