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

	def test_branch_needs_assignment(self):
		res = self.translate("def f(flag):\n\tif flag:\n\t\tx = 5\n\treturn x\n")
		self.assertEqual(res.returncode, 1)
		self.assertIn("x: not a known integer local", res.stderr)
