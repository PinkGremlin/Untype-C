import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def check_native(self, source):
		self.source.write_text(source)
		python = subprocess.run([sys.executable, self.source], capture_output=True)
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		build = subprocess.run(cmd, capture_output=True, text=True)
		self.assertEqual(build.returncode, 0, build.stderr)
		exe = Path(build.stdout.strip())
		native = subprocess.run([exe], capture_output=True)
		self.assertEqual(native.returncode, python.returncode, native.stderr)
		self.assertEqual(native.stdout, python.stdout)

	def test_boundaries_and_growth(self):
		self.check_native("""\
a = 9223372036854775807
b = -9223372036854775808
print(a + 1, b - 1)
x = 123456789
for i in range(5):
    x = x * x
print(x)
""")

	def test_signed_divmod(self):
		self.check_native("""\
a = 100000000000000000000000000000000000001
b = 300000000000000000001
print(-7 // 3, 7 // -3, -7 % 3, 7 % -3)
print(-a // b, a // -b, -a % b, a % -b)
""")

	def test_calls_loops_and_recursion(self):
		self.check_native("""\
def fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)

def grow(n):
    a = 1
    while n:
        a = a * 10 + n
        n = n - 1
    return a

print(fact(50), grow(50))
""")
