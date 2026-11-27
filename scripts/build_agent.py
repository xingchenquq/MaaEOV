# -*- coding: utf-8 -*-
r"""把 agent/ 冻结成单文件 exe（形态对齐 Maadori 的 build-agent）。

为什么冻结
----------
解释器形态（`python\python.exe` + `agent\main.py`）要把整套 Python 打进分发包，
`python/` 实占 158 MB，占完整包体积的八成。冻结后分发包只需一个 exe，
`interface.json` 的 child_exec 也从解释器换成 exe。

用法
----
    python scripts/build_agent.py               # 产物在 build-agent/dist/
    python scripts/build_agent.py --install     # 额外复制到 agent/maaeov-agent.exe
    python scripts/build_agent.py --out DIR     # 自定义中间产物目录

`--install` 存在的理由：PyInstaller 产物不能直接落进 `agent/`（打包/清理时容易被
自己删掉），而 `interface.json` 又要求 exe 就在 `agent/` 下，所以由本脚本搬运。

坑（实测，勿改）
----------------
conda 环境的 libffi 是 `Library/bin/ffi-8.dll`，默认不在 PATH 上。PyInstaller 分析
`_ctypes.pyd` 依赖时找不到它，打出的 exe 一启动就报
`ImportError: DLL load failed while importing _ctypes`。
故构建前把 `<env>/Library/bin`、`<env>/DLLs`、`<env>` 前置到 PATH，且必须 --clean，
否则 PyInstaller 会复用旧的分析缓存（TOC 不变就不会重新收集 DLL），症状照旧。
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "agent" / "main.py"
EXE_NAME = "maaeov-agent"


def _fail(msg: str) -> None:
    raise SystemExit(f"[build_agent] {msg}")


def _dll_search_dirs() -> list:
    """conda 解释器的 DLL 目录（顺序与 activation 脚本一致）。"""
    prefix = Path(sys.prefix)
    return [prefix / "Library" / "bin", prefix / "DLLs", prefix]


def _prepend_path() -> list:
    dirs = [str(d) for d in _dll_search_dirs() if d.is_dir()]
    os.environ["PATH"] = os.pathsep.join(dirs) + os.pathsep + os.environ.get("PATH", "")
    return dirs


def _maa_data_dirs() -> tuple:
    """返回 (maa/bin, MaaAgentBinary) 两个待内嵌的数据目录。"""
    spec = importlib.util.find_spec("maa")
    if spec is None or not spec.origin:
        _fail("找不到 maa 包，请先 pip install -r requirements-dev.txt")
    maa_bin = Path(spec.origin).parent / "bin"
    agent_binary = Path(spec.origin).parent.parent / "MaaAgentBinary"
    for d in (maa_bin, agent_binary):
        if not d.is_dir():
            _fail(f"缺少内嵌数据目录：{d}（重装 maafw / MaaAgentBinary 后再试）")
    return maa_bin, agent_binary


def build(out_dir: Path) -> Path:
    import PyInstaller.__main__

    maa_bin, agent_binary = _maa_data_dirs()
    preferred = _prepend_path()
    print(f"[build_agent] 解释器: {sys.executable}")
    print(f"[build_agent] DLL 搜索目录: {preferred}")
    print(f"[build_agent] 内嵌数据: {maa_bin} / {agent_binary}")

    args = [
        str(ENTRY),
        "--onefile",
        "--clean",
        "--noconfirm",
        f"--name={EXE_NAME}",
        f"--paths={ROOT / 'agent'}",
        f"--distpath={out_dir}",
        f"--workpath={ROOT / 'build-agent' / 'work'}",
        f"--specpath={ROOT / 'build-agent'}",
        f"--add-data={maa_bin}{os.pathsep}maa/bin",
        f"--add-data={agent_binary}{os.pathsep}MaaAgentBinary",
    ]
    print("[build_agent] 运行 PyInstaller ...")
    PyInstaller.__main__.run(args)

    exe = out_dir / (EXE_NAME + (".exe" if os.name == "nt" else ""))
    if not exe.is_file():
        _fail(f"打包失败，未找到 {exe}")
    return exe


def install(exe: Path) -> Path:
    dest = ROOT / "agent" / exe.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()  # Windows 下 copy2 覆盖运行中的 exe 会失败，先删
    shutil.copy2(exe, dest)
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="把 agent 冻结成单文件 exe")
    ap.add_argument("--out", default=str(ROOT / "build-agent" / "dist"),
                    help="PyInstaller 产物目录（默认 build-agent/dist，请勿指向运行目录）")
    ap.add_argument("--install", action="store_true",
                    help="构建后复制到 agent/maaeov-agent.exe（打包前必做）")
    ap.add_argument("--install-only", action="store_true",
                    help="跳过构建，仅把 --out 目录里已有的 exe 复制到 agent/")
    ap.add_argument("--no-smoke", action="store_true",
                    help="安装后不跑冒烟验证（默认会跑，失败即中止）")
    args = ap.parse_args(argv)

    out_dir = Path(args.out).expanduser()
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    exe = out_dir / (EXE_NAME + (".exe" if os.name == "nt" else ""))
    if not args.install_only:
        exe = build(out_dir)

    size_mb = exe.stat().st_size / 1024 / 1024
    print(f"[build_agent] 产物: {exe}（{size_mb:.1f} MB）")

    if args.install or args.install_only:
        if not exe.is_file():
            _fail(f"--install 需要先构建，未找到 {exe}")
        dest = install(exe)
        print(f"[build_agent] 已安装到: {dest}")
        if not args.no_smoke:
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "smoke_agent.py"),
                                "--exe", str(dest)])
            if r.returncode != 0:
                _fail("agent 冒烟未通过，禁止打包（确认无碍可用 --no-smoke 跳过）")
    else:
        print("[build_agent] 未安装到 agent/（加 --install 才会复制）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
