"""在 Visual Studio 的 x64 编译环境里运行一条命令。

用法：python vsrun.py <命令> [参数...]，命令的输出和退出码原样透传。
命令前不写 "--"（写了也接受）：在 PowerShell 里，"--" 之后的 -DNAME:BOOL=ON 会被从冒号处拆成两个参数。
由 agent-dotfiles 仓库的 sync.py 部署；存在的理由是各会话不必再各写一个调用 vcvars64.bat 的包装脚本。
用 Python 而不是 PowerShell 写：pwsh -File 也会这样拆参数，而且没有写法能避开。
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

INSTALLER = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio" / "Installer"


def die(message: str) -> None:
    sys.exit(f"vsrun: {message}")


def vs_environment() -> dict[str, str]:
    vswhere = INSTALLER / "vswhere.exe"
    if not vswhere.is_file():
        die(f"{vswhere} not found; install Visual Studio with the C++ workload")
    query = [str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
             "-property", "installationPath", "-utf8"]
    root = subprocess.run(query, capture_output=True, encoding="utf-8", check=True).stdout.strip()
    if not root:
        die("no Visual Studio installation with the C++ x64 tools")
    vcvars = Path(root) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    # vcvars64.bat 自己要在 PATH 上找 vswhere，找不到会打印一行无害但醒目的报错
    env = os.environ | {"PATH": f"{os.environ['PATH']};{INSTALLER}"}
    # /u 让 set 输出 UTF-16，含中文的变量值不受代码页影响
    setup = subprocess.run(f'cmd /u /s /c ""{vcvars}" >nul && set"', env=env, capture_output=True)
    values = dict(line.split("=", 1) for line in setup.stdout.decode("utf-16-le").splitlines() if "=" in line[1:])
    if "VCToolsInstallDir" not in values:
        die(f"{vcvars} did not set up the compiler environment:\n{setup.stderr.decode(errors='replace')}")
    return values


def main() -> int:
    command = sys.argv[1:]
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        die("usage: python vsrun.py <command> [args...]")
    env = dict(os.environ) if "VCToolsInstallDir" in os.environ else vs_environment()
    # CreateProcess 按父进程的 PATH 找程序，找不到只在新环境里的 cl.exe
    path = next(v for k, v in env.items() if k.upper() == "PATH")
    exe = shutil.which(command[0], path=path)
    if exe is None:
        die(f"{command[0]}: command not found in the Visual Studio environment")
    return subprocess.run([exe, *command[1:]], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
