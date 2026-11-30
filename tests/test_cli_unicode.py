import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"skills/hidrawing-ip-design/scripts"


class UnicodeCliTests(unittest.TestCase):
    def test_non_bmp_names_survive_legacy_windows_stdout_encoding(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)/"work"
            environment = dict(os.environ, PYTHONIOENCODING="cp936")
            created = subprocess.run([sys.executable, str(SCRIPTS/"project.py"), "init", "--project", str(work),
                                      "--name", "Camel 🐪 项目", "--max-image-jobs", "0"],
                                     env=environment, capture_output=True, check=False)
            self.assertEqual(created.returncode, 0, created.stdout+created.stderr)
            json.loads(created.stdout.decode("ascii"))
            state = json.loads((work/"project.json").read_text(encoding="utf-8"))
            self.assertEqual(state["name"], "Camel 🐪 项目")
            status = subprocess.run([sys.executable, str(SCRIPTS/"project.py"), "status", "--project", str(work)],
                                    env=environment, capture_output=True, check=False)
            self.assertEqual(status.returncode, 0, status.stdout+status.stderr)
            json.loads(status.stdout.decode("ascii"))


if __name__ == "__main__":
    unittest.main()
