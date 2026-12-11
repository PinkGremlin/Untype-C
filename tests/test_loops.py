import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def test_native_range(self):
		self.source.write_text("""\
def tally(start, stop, step):
    count = 0
    i = -1
    for i in range(start, stop, step):
        if i == 2:
            continue
        if i == -4:
            break
        count += 1
        stop = 100
        i = 99
    else:
        count += 50
    return count + i


def scaled(n):
    total = 0
    for i in range(n):
        for j in range(i + 1):
            total += (i + j) * 3
    return total


print(scaled(-1), scaled(5))
print(tally(0, 5, 1), tally(2, -6, -2), tally(0, 0, 1))
print(tally(9223372036854775806, 9223372036854775807, 2))
print(tally(-9223372036854775807, -9223372036854775808, -2))
for last in range(3):
    pass
print(last)
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)
		c = exe.with_suffix(".c").read_text()
		self.assertGreaterEqual(c.count("for ("), 4)
		self.assertNotIn("Python.h", c)

	def test_guarded_range(self):
		self.source.write_text("""\
import builtins
import sys

calls = []
sys.addaudithook(lambda name, args: calls.append(name) if name == "ctypes.call_function" else None)


def tally(n, step):
    total = 0
    for i in range(0, n, step):
        total += i
    return total


print(tally(5, 1))
try:
    tally(5, 0)
except ValueError as error:
    print(error)

range = lambda *args: (4, 4)
print(tally(5, 1))
del range

original = builtins.range
builtins.range = lambda *args: (9,)
try:
    print(tally(5, 1))
finally:
    builtins.range = original

if calls:
    print("native calls:", len(calls), file=sys.stderr)
""")
		want = subprocess.check_output([sys.executable, self.source], text=True)
		cmd = [sys.executable, CLI, self.source, "--run"]
		res = subprocess.run(cmd, capture_output=True, text=True)
		self.assertEqual(res.returncode, 0, res.stderr)
		self.assertEqual(res.stdout, want)
		if sys.implementation.name == "cpython":
			self.assertIn("native calls: 2\n", res.stderr)
