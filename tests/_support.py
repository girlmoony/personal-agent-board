"""Run every test against a fresh copy with no user data or configuration."""
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]


class BoardCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="board test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.db = self.root / "data" / "board.sqlite3"
        for name in ("server.py", "store.py", "agent.py", "board_mcp.py", "roster.py",
                     "board.js", "index.html", "style.css"):
            if (SOURCE / name).is_file():
                shutil.copyfile(SOURCE / name, self.root / name)

    def load(self, module_name):
        # A user may have a different local roster. Only import modules in
        # the temporary checkout, then restore the caller's import context.
        names = ("server", "store", "agent", "roster")
        saved = {name: sys.modules.pop(name) for name in names if name in sys.modules}
        sys.path.insert(0, str(self.root))
        try:
            module = importlib.import_module(module_name)
            self.assertEqual(Path(module.__file__).parent, self.root)
            return module
        finally:
            sys.path.pop(0)
            for name in names:
                sys.modules.pop(name, None)
            sys.modules.update(saved)

    def run_agent(self, *args, text=None):
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(self.root / "agent.py"), *map(str, args)],
            cwd=self.root, capture_output=True, encoding="utf-8", input=text, timeout=30,
        )

    def cli(self, *args, text=None):
        result = self.run_agent(*args, text=text)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)
