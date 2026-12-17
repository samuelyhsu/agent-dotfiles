import shutil
import tempfile
import unittest
from pathlib import Path

from aimgr.context import Context
from aimgr.windows import CpuSet, check_vscode_title, choose_perf_cores, format_ranges


def hybrid(p_cores: int, e_cores: int) -> list[CpuSet]:
    """P 核带超线程（每核 2 个逻辑处理器），E 核不带，编号方式与 Intel 12 代一致。"""
    sets, lp = [], 0
    for core in range(p_cores):
        sets += [CpuSet(0, lp, lp, 1), CpuSet(0, lp + 1, lp, 1)]
        lp += 2
    for _ in range(e_cores):
        sets.append(CpuSet(0, lp, lp, 0))
        lp += 1
    return sets


class PerfCoresTest(unittest.TestCase):
    def test_hybrid_keeps_two_fastest_physical_cores_free(self):
        # i9-12900KS：8P（逻辑 0-15）+ 8E（16-23），实测值
        self.assertEqual(choose_perf_cores(hybrid(8, 8)), ("0-11", "P-cores"))

    def test_small_cpu_still_pins_half(self):
        uniform = [CpuSet(0, i, i, 0) for i in range(4)]
        self.assertEqual(choose_perf_cores(uniform), ("0-1", "cores"))
        self.assertEqual(choose_perf_cores([CpuSet(0, i, i, 0) for i in range(3)]), ("0-1", "cores"))
        self.assertEqual(choose_perf_cores([CpuSet(0, 0, 0, 0)]), ("0", "cores"))

    def test_ignores_other_processor_groups(self):
        sets = hybrid(4, 0) + [CpuSet(1, 0, 0, 1)]
        self.assertEqual(choose_perf_cores(sets), ("0-3", "cores"))

    def test_format_ranges(self):
        self.assertEqual(format_ranges([0, 1, 2, 4, 6, 7]), "0-2,4,6-7")


class VscodeTitleTest(unittest.TestCase):
    def test_commented_out_setting_does_not_count(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ctx = Context(repo=tmp, home=tmp, os="windows", env={"APPDATA": str(tmp)}, local_dir=tmp)
        settings = tmp / "Code" / "User" / "settings.json"
        settings.parent.mkdir(parents=True)
        for text, ok in (
            ('{\n  // "window.title": "${rootName}",\n  "a": 1\n}\n', False),
            ('{\n  /* "window.title": "${rootName}" */\n  "a": 1\n}\n', False),
            ('{"files.exclude": {"**/*.pyc": true}, "u": "https://x",\n "window.title": "${rootName}", "g": "*/"}', True),
            ('{\n  "window.title": "${rootName}"\n}\n', True),
            ('{"window.title": "${rootName}"}', True),
        ):
            settings.write_text(text, encoding="utf-8")
            self.assertEqual(check_vscode_title(ctx) is None, ok, text)


if __name__ == "__main__":
    unittest.main()
