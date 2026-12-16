#!/usr/bin/env python3
"""把本仓库的全局提示词、skills 和配置部署到本机各 agent 工具。用法见 README.md。"""

import argparse
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("sync.py needs Python 3.11+ (it uses tomllib)")

from aimgr.context import Context  # noqa: E402
from aimgr.engine import run  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy global agent instructions, skills and settings from this repo.")
    parser.add_argument("--dry-run", action="store_true", help="show the plan and diffs; write nothing")
    parser.add_argument("--force", action="store_true", help="overwrite targets that were modified outside this repo")
    args = parser.parse_args()
    # diff 里有中文，Windows 旧控制台代码页编不出某些字符时宁可显示替代符也不要中途崩溃。
    sys.stdout.reconfigure(errors="replace")
    return run(Context.current(Path(__file__).resolve().parent), dry_run=args.dry_run, force=args.force)


if __name__ == "__main__":
    sys.exit(main())
