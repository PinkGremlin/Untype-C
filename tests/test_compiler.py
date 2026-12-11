import ctypes
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


CLI = Path(__file__).resolve().parents[1] / "src/main.py"
I64 = ctypes.c_int64


class CompilerTests(unittest.TestCase):
	def setUp(self):
		tmp = TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.root = Path(tmp.name)
		self.source = self.root / "calc.py"

	def translate(self, source):
		self.source.write_text(source)
		return subprocess.run(
			[sys.executable, CLI, self.source, "-o", self.root],
			capture_output=True, text=True,
		)

	def test_lowering(self):
		for i, op in enumerate(("+", "-")):
			source = f"def adjust(a, b):\n\ta = a {op} 7\n\treturn -(a * b)\n"
			source += "def gap(x, y):\n\treturn x - y * 2\n"
			res = self.translate(source)
			self.assertEqual(res.returncode, 0, res.stderr)
			c = Path(res.stdout.strip())
			text = c.read_text()
			self.assertNotIn("Python.h", text)
			self.assertNotIn("PyObject", text)
			if i:
				self.assertNotEqual(previous, text)
			previous = text
			lib = self.root / f"calc{i}.so"
			subprocess.run(["cc", "-std=c11", "-Werror", "-shared", "-fPIC", c, "-o", lib], check=True)
			native = ctypes.CDLL(str(lib))
			py = {}
			exec(source, py)
			for name in ("adjust", "gap"):
				fn = getattr(native, "untype_v_" + name)
				fn.argtypes = [I64, I64, ctypes.POINTER(I64)]
				fn.restype = ctypes.c_bool
				out = I64()
				for a, b in [(3, 2), (-12, 9), (0, -2), (23, 0)]:
					self.assertTrue(fn(a, b, ctypes.byref(out)))
					self.assertEqual(out.value, py[name](a, b))
			fn = native.untype_v_gap
			out.value = 42
			self.assertFalse(fn(0, 1 << 62, ctypes.byref(out)))
			self.assertEqual(out.value, 42)

	def test_unsupported(self):
		res = self.translate("def run(x):\n\tx = 'changed'\n\treturn x\n")
		self.assertEqual(res.returncode, 1)
		self.assertIn("calc.py:2:6: run: Constant", res.stderr)
		self.assertFalse((self.root / "calc.c").exists())

	def test_mixed_module(self):
		res = self.translate("def other(x):\n\treturn len(x)\ndef answer():\n\treturn -42\n")
		self.assertEqual(res.returncode, 0, res.stderr)
		self.assertIn("other: Call", res.stderr)
		c = Path(res.stdout.strip()).read_text()
		self.assertIn("untype_v_answer", c)
		self.assertNotIn("untype_v_other", c)

	def test_guarded_run(self):
		self.source.write_text("""\
import sys

calls = []


def audit(event, args):
    if event == "ctypes.call_function":
        calls.append(event)


sys.addaudithook(audit)


def add(hook, result):
    return hook + result


def keep(n):
    return n


class Custom(int):
    def __add__(self, other):
        return "overloaded"


def changed():
    value = 1
    value = "text"
    return value


large = int("1000")
print(add(result=3, hook=2), add("a", "b"), add(1.5, 2))
print(add(2**63 - 1, 1), add(2**70, 1), add(True, 1))
print(add(Custom(2), 5), keep(large) is large, changed(), sys.argv[1:])
if calls:
    print("native calls:", len(calls), file=sys.stderr)
""")
		args = ["hello", "--flag"]
		want = subprocess.check_output([sys.executable, self.source, *args], text=True)
		res = subprocess.run(
			[sys.executable, CLI, "--run", self.source, "--", *args],
			capture_output=True, text=True,
		)
		self.assertEqual(res.returncode, 0, res.stderr)
		self.assertEqual(res.stdout, want)
		self.assertIn("changed: Constant", res.stderr)
		if sys.implementation.name == "cpython":
			self.assertIn("native calls: 3\n", res.stderr)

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

	def test_script_rejects_unsupported_calls(self):
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		cases = [
			("def f(x):\n\treturn f('text')\nf(1)\n", "recursive argument types changed"),
			("def f(x):\n\treturn x + 1\nprint(f('text'))\n", "expected an integer or boolean"),
			("f(2)\ndef f(x):\n\treturn x\n", "not a known script function"),
		]
		for source, note in cases:
			with self.subTest(note=note):
				self.source.write_text(source)
				res = subprocess.run(cmd, capture_output=True, text=True)
				self.assertNotEqual(res.returncode, 0)
				self.assertIn(note, res.stderr)
				self.assertFalse(self.source.with_suffix("").exists())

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
