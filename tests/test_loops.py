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


	def test_native_while(self):
		self.source.write_text("""\
def test(n, stop):
    count = 0
    while n > 0 and 12 // n >= 0:
        n -= 1
        if n == 2:
            continue
        if n == stop:
            break
        count += 1
    else:
        count += 50
    return count


def condition(n):
    print("condition", n)
    return n > 0


def nested(n):
    total = 0
    while condition(n):
        n -= 1
        for i in range(3):
            if i == n:
                break
            total += i
        else:
            total += 10
    else:
        total += 100
    return total


def only_else(n):
    while n < 0:
        n += 1
    else:
        return 7


def zero(n):
    while n:
        n -= 1
    else:
        n += 4
    return n


print(test(0, -1), test(5, -1), test(5, 1))
print(nested(3), only_else(0), zero(0))
value = "first"
while value:
    value = value[1:]
else:
    print("empty", value)
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)
		c = exe.with_suffix(".c").read_text()
		self.assertIn("while (true)", c)
		self.assertNotIn("Python.h", c)

	def test_guarded_while(self):
		self.source.write_text("""\
import sys


def sum_down(n):
    total = 0
    while n > 0:
        total += n
        n -= 1
    else:
        total += 1
    return total


def overflow_once(n):
    while n > 0:
        n += 1
        break
    return 0


calls = []
sys.addaudithook(lambda name, args: calls.append(name) if name == "ctypes.call_function" else None)
print(sum_down(4), sum_down(0), sum_down(4.0), overflow_once(9223372036854775807))
if calls:
    print("native calls:", len(calls), file=sys.stderr)
""")
		want = subprocess.check_output([sys.executable, self.source], text=True)
		res = subprocess.run([sys.executable, CLI, "--run", self.source], capture_output=True, text=True)
		self.assertEqual(res.returncode, 0, res.stderr)
		self.assertEqual(res.stdout, want)
		if sys.implementation.name == "cpython":
			self.assertIn("native calls: 3", res.stderr)

	def test_while_definite_assignment(self):
		result = self.translate("def f(n):\n    while n:\n        x = 1\n        break\n    return x\n")
		self.assertNotEqual(result.returncode, 0)
		self.assertIn("x: not a known integer local", result.stderr)
