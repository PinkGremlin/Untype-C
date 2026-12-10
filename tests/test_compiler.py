import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory


CLI = Path(__file__).resolve().parents[1] / "src/main.py"


class CompilerTests(unittest.TestCase):
    def test_add(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "calc.py"
            source.write_text("def add(a, b):\n    return a + b\n")
            cmd = [sys.executable, str(CLI), str(source), "-o", tmp]
            lib = subprocess.check_output(cmd, text=True).strip()
            spec = spec_from_file_location("calc", lib)
            calc = module_from_spec(spec)
            spec.loader.exec_module(calc)

            pairs = [(2, 3), (0.5, 1.0), (1.5, 2), (2**63 - 1, 1), (2**80, 1), ("a", "b")]
            for a, b in pairs:
                with self.subTest(a=a, b=b):
                    self.assertEqual(calc.add(a, b), a + b)
            self.assertEqual(calc.add(b=3, a=2), 5)
            with self.assertRaises(TypeError):
                calc.add(1, "a")

    def test_subtract_and_multiply(self):
        for name, symbol in (("sub", "-"), ("mul", "*")):
            with self.subTest(op=name), TemporaryDirectory() as tmp:
                source = Path(tmp) / f"{name}.py"
                source.write_text(f"def run(a, b):\n    return a {symbol} b\n")
                cmd = [sys.executable, str(CLI), str(source), "-o", tmp]
                ir = subprocess.check_output([*cmd, "--dump-ir"], text=True)
                self.assertIn(f"%0 = {name} a, b", ir)
                lib = subprocess.check_output(cmd, text=True).strip()
                spec = spec_from_file_location(name, lib)
                mod = module_from_spec(spec)
                spec.loader.exec_module(mod)
                for a, b in ((3, 2), (3.0, 2.0), (-2**63, 2), (2**80, 3)):
                    want = a - b if name == "sub" else a * b
                    self.assertEqual(mod.run(a, b), want)
