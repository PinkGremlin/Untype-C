import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def test_native_recursion(self):
		self.source.write_text("""\
def factorial(n):
    if n > 1:
        return n * factorial(n - 1)
    return 1


def even(n):
    if n == 0:
        return True
    return odd(n - 1)


def odd(n):
    if n == 0:
        return False
    return even(n - 1)


def relay(n, word):
    if not n:
        return word
    return relay(n - 1, word)


print(factorial(0), factorial(10), even(12), odd(12), relay(5, "done"))
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)
		c = exe.with_suffix(".c").read_text()
		self.assertIn("bool *out", c)
		self.assertIn("untype_text *out", c)
		self.assertNotIn("Python.h", c)

	def test_recursion_depth(self):
		self.source.write_text("def repeat(n):\n\treturn repeat(n)\nrepeat(0)\n")
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		res = subprocess.run([exe], capture_output=True, text=True, timeout=5)
		self.assertEqual(res.returncode, 1)
		self.assertIn("recursion depth limit exceeded", res.stderr)
