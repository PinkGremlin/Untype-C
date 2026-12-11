import subprocess
import sys
from pathlib import Path

from support import CLI, CompilerTest


class Tests(CompilerTest):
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


	def compile_native(self, source):
		self.source.write_text(source)
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		return subprocess.run(cmd, capture_output=True, text=True)

	def test_text_views(self):
		build = self.compile_native(r"""
def window(value, low, high):
    return value[low:high]


def inspect(value, needle, i, low, high):
    part = window(value, low, high)
    print(len(value), len(part), value[i], part)
    print(needle in part, needle not in value, needle < part, needle <= part,
          needle > part, needle >= part, needle == part, needle != part)
    if part and len(part) > 1:
        print(part[-1], part[:1], part[-2:])


def bound(label, value):
    print(label)
    return value


inspect("A\u00e9\u0301\U0001f600\x00Z", "\U0001f600\x00", -2, -3, None)
inspect("\u00e9\u6c34x", "\u00e9", True, -9223372036854775808, 9223372036854775807)
inspect("abc", "", 0, 99, 1)
inspect("\u00e9", "\u00e9", -1, False, True)
print(len(""), "" in "", "" not in "", "a" < "a\x00", "\u00ff" < "\u0100")
print("\u00e9x"[bound("start", 0):bound("stop", 1)])
if "x" in "" and ""[bound("skipped", 0)]:
    print("unreachable")
""")
		self.assertEqual(build.returncode, 0, build.stderr)
		exe = Path(build.stdout.strip())
		want = subprocess.check_output([sys.executable, self.source])
		self.source.unlink()
		self.assertEqual(subprocess.check_output([exe]), want)
		c = exe.with_suffix(".c").read_text()
		self.assertNotIn("Python.h", c)
		self.assertNotIn("PyObject", c)

	def test_text_index_error(self):
		build = self.compile_native("""
def mark(label, index):
    print(label)
    return index


print("before")
print("x"[mark("index", -2)], mark("after", 0))
""")
		self.assertEqual(build.returncode, 0, build.stderr)
		python = subprocess.run([sys.executable, self.source], capture_output=True)
		native = subprocess.run([build.stdout.strip()], capture_output=True)
		self.assertEqual(native.returncode, python.returncode)
		self.assertEqual(native.stdout, python.stdout)
		self.assertIn(b"IndexError: string index out of range", python.stderr)
		self.assertIn(b"IndexError: string index out of range", native.stderr)

	def test_len_shadowing(self):
		build = self.compile_native("""
def len(value):
    return 42


def size(value):
    return len(value)


print(size("not the built-in"))
""")
		self.assertEqual(build.returncode, 0, build.stderr)
		self.assertEqual(subprocess.check_output([build.stdout.strip()]), b"42\n")
		for source in (
			'len = 5\ndef size(value):\n    return len(value)\nprint(size("x"))\n',
			'def size(len):\n    return len("x")\nprint(size(5))\n',
		):
			with self.subTest(source=source):
				build = self.compile_native(source)
				self.assertNotEqual(build.returncode, 0)
				self.assertIn("len: not a known script function", build.stderr)

	def test_stepped_slice_uses_python(self):
		build = self.compile_native(r'print("A\u00e9\U0001f600"[::-1])' + "\n")
		self.assertNotEqual(build.returncode, 0)
		self.assertIn("explicit string slice steps are not supported", build.stderr)
		want = subprocess.check_output([sys.executable, self.source])
		got = subprocess.check_output([sys.executable, CLI, "--run", self.source])
		self.assertEqual(got, want)

	def test_dynamic_strings(self):
		source = r"""
def label(text, n):
    start = f"{text!s}\x00"
    alias = start
    text = f"{text} {n} {True} {None}"
    start += text
    start = start[1:]
    print(alias, start)
    return start[-6:]


def repeat(text, n):
    if n == 0:
        return text[:]
    return repeat(f"{text}{n}", n - 1)


value = label("\u00e9\U0001f600", -9223372036854775808)
print(value, len(value), f"{{{value}}}", str(), str(False), str(9223372036854775807))
print(repeat(f"{value[1:]}", 3))

part = ""
for i in range(4):
    part = f"part={i}"
    if i == 0:
        continue
    print(part)
    break
else:
    print(f"unexpected {i}")
print(part)

"""
		translated = self.translate(source)
		self.assertEqual(translated.returncode, 0, translated.stderr)
		want = subprocess.check_output([sys.executable, self.source])
		c = Path(translated.stdout.strip())
		exe = self.root / "native"
		subprocess.run(["cc", "-std=c11", c, "-o", exe, "-lgmp"], check=True)
		self.source.unlink()
		self.assertEqual(subprocess.check_output([exe]), want)

	def test_text_methods(self):
		build = self.compile_native(r"""
def search(text, needle, lo, hi):
    print(text.find(needle, lo, hi), text.rfind(needle, lo, hi),
          text.count(needle, lo, hi), text.startswith(needle, lo, hi),
          text.endswith(needle, lo, hi))


s = f"\u00e9\x00\U0001f600\u00e9"
search(s, "\u00e9", None, 4)
search(s, "", 5, None)
search(s, "", 3, 2)
search(s, "", -9223372036854775808, 9223372036854775807)
print(s.index("\u00e9"), s.rindex("\u00e9"), s.index("\U0001f600", -3))
print(s.removeprefix("\u00e9"), s.removesuffix("\u00e9"), s.removesuffix(""))
print(s.replace("\u00e9", "\u6c34"), s.replace("", "_", 3), s.replace("", "_"),
      s.replace(s, ""), s.replace(s, "changed", False))
print("\u2003\x1c \u00e9\t\u00a0".strip(), "\u00e9\x00xyz".lstrip("\x00\u00e9"),
      "xyz\U0001f600\U0001f600".rstrip("\U0001f600"), s.strip(""), s.strip(None))
print("".isascii(), s.isascii(), "\x00".isascii(), "".isspace(), "\u2003\x1c".isspace(), s.isspace())
""")
		self.assertEqual(build.returncode, 0, build.stderr)
		want = subprocess.check_output([sys.executable, self.source])
		self.assertEqual(subprocess.check_output([build.stdout.strip()]), want)

	def test_text_search_error(self):
		build = self.compile_native('print("before")\nprint(f"abc".rindex("x"))\n')
		self.assertEqual(build.returncode, 0, build.stderr)
		python = subprocess.run([sys.executable, self.source], capture_output=True)
		native = subprocess.run([build.stdout.strip()], capture_output=True)
		self.assertEqual(native.returncode, python.returncode)
		self.assertEqual(native.stdout, python.stdout)
		self.assertIn(b"ValueError: substring not found", native.stderr)


	def test_float_values(self):
		self.source.write_text("""\
def choose(flag):
    if flag:
        return -0.0
    return 1.5

def classify(value):
    if value:
        return value > 1.0
    return value == 0.0

print(type(1.5), type(choose(1)), classify(choose(0)), classify(choose(1)))
print(bool(-0.0), bool(0.125), 2.0 > -3.0, 1.0 == 1.0)
""")
		want = subprocess.check_output([sys.executable, self.source])
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		exe = Path(subprocess.check_output(cmd, text=True).strip())
		self.assertEqual(subprocess.check_output([exe]), want)

	def test_float_unsupported(self):
		cmd = [sys.executable, CLI, self.source, "--exe", "-o", self.root]
		for source in ('print(1.5)', 'print(str(1.5))', 'print(1.0 == 1)', 'print(type(1e999))'):
			self.source.write_text(source)
			res = subprocess.run(cmd, capture_output=True, text=True)
			self.assertNotEqual(res.returncode, 0, source)
