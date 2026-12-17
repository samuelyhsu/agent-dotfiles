import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from aimgr.context import Context
from aimgr.prereqs import missing_prereqs


class PrereqsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.installer = self.tmp / "Microsoft Visual Studio" / "Installer"
        self.installer.mkdir(parents=True)
        self.zshenv = self.tmp / ".zshenv"
        self.zshenv.write_text("[[ -n $CLAUDECODE ]] && setopt no_nomatch\n", encoding="utf-8")

    def missing(self, os_name: str, *path: Path) -> list[str]:
        env = {"PATH": ";".join(map(str, path)) if sys.platform == "win32" else ":".join(map(str, path)), "PROGRAMFILES(X86)": str(self.tmp)}
        return missing_prereqs(Context(repo=self.tmp, home=self.tmp, os=os_name, env=env, local_dir=self.tmp))

    def test_names_the_install_command_of_the_platform(self):
        for os_name, command in (("windows", "winget install"), ("macos", "brew install poppler"), ("linux", "apt-get install")):
            (line,) = self.missing(os_name, self.tmp)
            self.assertIn(command, line)

    def test_macos_needs_zsh_to_pass_unmatched_globs_through(self):
        self.zshenv.write_text("export A=1\n", encoding="utf-8")
        self.assertIn("setopt no_nomatch", self.missing("macos", self.tmp)[-1])
        self.zshenv.unlink()
        self.assertIn("setopt no_nomatch", self.missing("macos", self.tmp)[-1])
        self.assertEqual(len(self.missing("linux", self.tmp)), 1)

    @unittest.skipUnless(sys.platform == "win32", "needs .exe lookup")
    def test_silent_once_everything_is_on_path(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "pdftoppm.exe").touch()
        (self.installer / "vswhere.exe").touch()
        (line,) = self.missing("windows", bin_dir)
        self.assertIn(str(self.installer), line)
        self.assertEqual(self.missing("windows", bin_dir, self.installer), [])


if __name__ == "__main__":
    unittest.main()
