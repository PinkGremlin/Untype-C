import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
	def test_builtins_and_text_loops(self):
		self.source.write_text("""\
def collect(s):
    result = ""
    for char in s:
        s = "changed"
        if char == "b":
            continue
        if char == "!":
            break
        result += char
    else:
        result += "."
    return result


def calc(n):
    result = 0
    while bool(n):
        result += abs(n)
        n += 1
    return result


print(collect("a\\u03a9b"), collect("hi!more"), collect(""))
print(calc(-3), abs(True), int(False), int(), bool(), bool(""), bool("x"))
print(str(), str(42), len("\\U0001f642\\x00"))
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)
		self.assertNotIn("Python.h", exe.with_suffix(".c").read_text())

	def test_builtin_shadowing(self):
		self.source.write_text("""\
def abs(n):
    return n + 7

print(abs(-2))
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)

	def test_unsupported_iterable_and_builtin(self):
		for source in ('for x in [1, 2]:\n    print(x)\n', 'print(int("12"))\n'):
			self.source.write_text(source)
			res = subprocess.run([sys.executable, CLI, self.source, "--exe", "-o", self.root],
				capture_output=True, text=True)
			self.assertNotEqual(res.returncode, 0)


	def test_abs_overflow_and_empty_loop(self):
		self.source.write_text('print(abs(-9223372036854775808))\n')
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		res = subprocess.run([exe], capture_output=True)
		self.assertEqual(res.returncode, 0)
		self.assertEqual(res.stdout, b"9223372036854775808\n")


		self.source.write_text('for ch in "":\n    pass\nprint(ch)\n')
		res = subprocess.run(cmd, capture_output=True, text=True)
		self.assertNotEqual(res.returncode, 0)


	def test_type_values(self):
		self.source.write_text("""\
def get(n):
    if n:
        return type(1)
    return type("x")

def show(value):
    print(value, value == type(1), value != type("x"))
    print(str(value), bool(value), type(value))

def effect():
    print("evaluated")
    return 1

show(get(1))
show(get(0))
print(type(True), type(None), type(effect()))
print(f"{type(3)}", type(3) == "int", type(3) == type(4))
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)

	def test_type_shadowing_and_rejection(self):
		self.source.write_text("""\
def type(x):
    return x + 2

print(type(3))
""")
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), b"5\n")
		for source in ('print(type(1, 2, 3))\n', 'print(type(1) < type("a"))\n'):
			self.source.write_text(source)
			res = subprocess.run(cmd, capture_output=True, text=True)
			self.assertNotEqual(res.returncode, 0)
