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
            out = Path(tmp) / "build"
            cmd = [sys.executable, str(CLI), str(source), "-o", str(out), "--extension"]
            lib = subprocess.check_output(cmd, text=True).strip()
            self.assertEqual(list(out.iterdir()), [Path(lib)])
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
                out = Path(tmp) / "build"
                cmd = [sys.executable, str(CLI), str(source), "-o", str(out), "--extension"]
                ir = subprocess.check_output([*cmd, "--dump-ir"], text=True)
                self.assertIn(f"%0 = {name} a, b", ir)
                self.assertFalse(out.exists())
                lib = subprocess.check_output([*cmd, "--emit-c"], text=True).strip()
                self.assertTrue((out / f"{name}.c").is_file())
                spec = spec_from_file_location(name, lib)
                mod = module_from_spec(spec)
                spec.loader.exec_module(mod)
                for a, b in ((3, 2), (3.0, 2.0), (-2**63, 2), (2**80, 3)):
                    want = a - b if name == "sub" else a * b
                    self.assertEqual(mod.run(a, b), want)

    def test_executable(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "demo.py"
            script = "import sys\n\ndef add(a, b):\n    return a + b\n"
            script += "if __name__ == '__main__':\n    print(add(2, 3), add.__module__, sys.argv[1])\n"
            source.write_text(script)
            cmd = [sys.executable, str(CLI), source.name]
            name = subprocess.check_output(cmd, cwd=tmp, text=True).strip()
            exe = Path(tmp) / name
            self.assertEqual(list(exe.parent.iterdir()), [exe])
            with exe.open("rb") as f:
                self.assertEqual(f.read(4), b"\x7fELF")
            source.unlink()
            output = subprocess.check_output([exe, "hello"], text=True)
            self.assertEqual(output, "5 _untype_native hello\n")
