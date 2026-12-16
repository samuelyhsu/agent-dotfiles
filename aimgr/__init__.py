"""把本仓库的全局提示词、skills 和配置部署到本机各 agent 工具的用户级位置。"""

import sys
from pathlib import Path

# tomlkit 随仓库附带，新机器只需 Python 3.11+，不用 pip、不用联网。
_VENDOR = str(Path(__file__).resolve().parent.parent / "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)
