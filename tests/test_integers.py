import ctypes
import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest

I64 = ctypes.c_int64


class Tests(CompilerTest):
	def test_lowering(self):
		previous = None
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
			subprocess.run(["cc", "-std=c11", "-Werror", "-shared", "-fPIC", c, "-o", lib, "-lgmp"], check=True)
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
