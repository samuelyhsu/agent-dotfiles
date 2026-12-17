import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

VSRUN = Path(__file__).resolve().parent.parent / "machine" / "windows" / "vsrun.py"


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class VsrunTest(unittest.TestCase):
    def run_vsrun(self, *args: str) -> subprocess.CompletedProcess:
        # 已在 VS 环境里时不再准备一遍：借此不装 VS 也能测参数传递
        env = os.environ | {"VCToolsInstallDir": "x"}
        return subprocess.run([sys.executable, str(VSRUN), *args], env=env, capture_output=True, text=True, encoding="utf-8")

    def test_arguments_and_exit_code_pass_through(self):
        args = ["-DNAME:BOOL=ON", "with space", 'q"uote', "", "a\\"]
        code = "import json, sys; print(json.dumps(sys.argv[1:])); sys.exit(7)"
        for prefix in ((), ("--",)):
            result = self.run_vsrun(*prefix, sys.executable, "-c", code, *args)
            self.assertEqual((json.loads(result.stdout), result.returncode), (args, 7))

    def test_unknown_command_is_named(self):
        result = self.run_vsrun("no-such-tool")
        self.assertEqual(result.returncode, 1)
        self.assertIn("vsrun: no-such-tool: command not found", result.stderr)


if __name__ == "__main__":
    unittest.main()
