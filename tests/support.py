import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


CLI = Path(__file__).resolve().parents[1] / "src" / "main.py"


class CompilerTest(unittest.TestCase):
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
