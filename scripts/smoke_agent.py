# -*- coding: utf-8 -*-
"""agent 冻结 exe 的冒烟验证（不连模拟器，对齐 Maadori 的 debug/smoke_agent.py）。

存在的理由：unittest 全绿 ≠ 冻结 exe 能启动。PyInstaller 冻结态漏模块、
conda 的 ffi-8.dll 没收进去、DLL 版本错配，都只在真启动时暴露
（2026-11-27 实测：漏 ffi-8.dll 时 exe 一启动就 ImportError: _ctypes）。

判据（硬失败 → 退出码 1）
------------------------
* exe 不存在 / 无法执行；
* 输出含 ImportError / Traceback（冻结态漏模块）；
* 启动 15 秒内没出现自检日志（`"event"："selfcheck"`）——正常应 ~1 秒。

通过判据
--------
* 自检日志出现且 result=ok；
* 进程被超时杀掉（exit 124/timeout）= 健康——agent 正在等 MFA 连它，
  没有宿主就 hang，这是预期行为（与 Maadori 同判据）。

用法::

    python scripts/smoke_agent.py                    # 默认测 agent/maaeov-agent.exe
    python scripts/smoke_agent.py --exe PATH         # 指定 exe
    python scripts/smoke_agent.py --timeout 30       # 放宽超时（慢机器/杀软扫描）
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXE = ROOT / "agent" / "maaeov-agent.exe"

#: 冻结态漏模块的标志性输出
FAIL_MARKERS = ("ImportError", "Traceback", "DLL load failed")
#: 自检日志（[MFA]{json} 结构化输出，module=自检）
SELFCHECK_RE = re.compile(r'"module"[:：]\s*"自检".*?"result"[:：]\s*"(ok|fail)"')
#: 注册规模日志（main.py 启动时打印）
REGISTER_RE = re.compile(
    r'"module"[:：]\s*"启动".*?"msg"[:：]\s*"已注册\s*(\d+)\s*个自定义动作\s*/\s*(\d+)\s*个自定义识别"')

#: 与 tests/test_agent_registration.py 保持一致：只统计真正会被 main.py 导入的模块
SAMPLE_MODULES = {"my_reco"}


def expected_registration():
    """从源码装饰器统计期望的动作/识别数量（防止"导入被删→动作变 null"再次漏网）。"""
    actions = recos = 0
    for f in (ROOT / "agent").glob("*.py"):
        if f.stem in SAMPLE_MODULES or f.stem in ("main", "paths"):
            continue
        text = f.read_text(encoding="utf-8")
        actions += len(re.findall(r"@AgentServer\.custom_action\(", text))
        recos += len(re.findall(r"@AgentServer\.custom_recognition\(", text))
    return actions, recos


def _decode(raw: bytes) -> str:
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def smoke(exe: Path, timeout: float) -> int:
    if not exe.is_file():
        print(f"[smoke] FAIL：exe 不存在：{exe}")
        return 1

    # 在独立临时目录里跑，避免污染项目/运行目录（Toolkit.init_option("./") 会写文件）
    with tempfile.TemporaryDirectory(prefix="maaeov_smoke_") as tmp:
        print(f"[smoke] 启动 {exe.name}（cwd={tmp}，超时 {timeout:.0f}s，被超时杀掉=健康）")
        t0 = time.time()
        # PyInstaller onefile 引导器会派生同名子进程：只 proc.kill() 父进程时，
        # 子进程仍握着 stdout 管道，communicate() 会永远等下去（实测卡死）。
        # 所以超时必须 taskkill /T 杀整棵进程树。
        out = b""
        try:
            proc = subprocess.Popen(
                [str(exe), "smoke-socket"],
                cwd=tmp,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
        except OSError as e:
            print(f"[smoke] FAIL：exe 无法执行：{e!r}")
            return 1
        try:
            out, _ = proc.communicate(timeout=timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True)
            try:
                out, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                out = b""
            code = None
        elapsed = time.time() - t0

    text = _decode(out)
    m = SELFCHECK_RE.search(text)
    selfcheck = m.group(1) if m else None

    fails = []
    if code is None:
        print(f"[smoke] 进程等待 MFA 连接中被超时终止（{elapsed:.1f}s）——预期行为")
    else:
        fails.append(f"进程提前退出（exit={code}，{elapsed:.1f}s），未等到宿主连接")
    for marker in FAIL_MARKERS:
        if marker in text:
            fails.append(f"输出含冻结态漏模块标志：{marker}")
    if selfcheck is None:
        fails.append("未捕获到自检日志（正常应在启动 ~1s 内输出）")
    elif selfcheck == "fail":
        fails.append("自检 result=fail（见上方 JSON 的 problems 字段）")

    if selfcheck:
        print("[smoke] 自检输出已捕获（result=%s）" % selfcheck)

    # 注册规模：唯一定量信号。2026-11-27 ruff --fix 删掉三个注册导入后，
    # 进程照常启动、自检照常 ok，只有这里的数字会掉下来。
    reg = REGISTER_RE.search(text)
    want_a, want_r = expected_registration()
    if reg is None:
        fails.append("未捕获到注册规模日志（agent/main.py 启动应打印「已注册 N / M」）")
    else:
        got_a, got_r = int(reg.group(1)), int(reg.group(2))
        print(f"[smoke] 注册: {got_a} 动作 / {got_r} 识别（源码装饰器 {want_a} / {want_r}）")
        if (got_a, got_r) != (want_a, want_r):
            fails.append(
                f"注册数不符：实际 {got_a}/{got_r} ≠ 源码 {want_a}/{want_r}"
                "——多半是 agent/main.py 的注册导入被删（每个都要带 noqa: F401）")

    if fails:
        print("[smoke] FAIL：")
        for f in fails:
            print("  -", f)
        if os.environ.get("SMOKE_DEBUG"):
            print("--- 原始输出 ---")
            print(text[:4000])
        return 1
    print(f"[smoke] PASS：exe 可启动、模块完整、自检通过（{elapsed:.1f}s）")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="冻结 agent 冒烟验证（不连模拟器）")
    ap.add_argument("--exe", default=str(DEFAULT_EXE), help="待测 exe 路径")
    ap.add_argument("--timeout", type=float, default=15.0,
                    help="等待自检日志的超时秒数（默认 15）")
    args = ap.parse_args(argv)
    return smoke(Path(args.exe).expanduser(), args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
