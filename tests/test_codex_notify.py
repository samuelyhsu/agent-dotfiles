import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell 5.1")
class CodexQuestionNotifyTest(unittest.TestCase):
    def test_question_lifecycle_and_visible_controls(self):
        scratch = Path(__file__).resolve().parents[1] / "scratch"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(Path(__file__).with_suffix(".ps1")),
                    str(Path(folder) / "rollout-test.jsonl"),
                ],
                check=True,
                timeout=30,
            )
