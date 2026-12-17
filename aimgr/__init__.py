"""把本仓库的全局提示词、skills 和配置部署到本机各 agent 工具的用户级位置。"""

import sys
from pathlib import Path

# 第三方库随仓库附带，新机器有 Python 就能跑，不用 pip、不用联网。
# 读 TOML 一律用 tomli 而不是标准库 tomllib：3.10 没有 tomllib，各版本走同一个解析器行为才一致。
_VENDOR = str(Path(__file__).resolve().parent.parent / "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)
