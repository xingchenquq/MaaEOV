# -*- coding: utf-8 -*-
"""切换 agent 入口形态：解释器（python/）<-> 冻结 exe（agent/maaeov-agent.exe）。

为什么要有开关
--------------
冻结 exe 的好处是分发包不再依赖 `python/`（152 MB）与内嵌 maafw 版本，代价是：
每次改 `agent/*.py` 都要重建（约 30 s，产物 50 MB），且资源 OTA 包会从 22 MB 涨到 71 MB。
日常小改动没必要背这个代价，所以做成可切换：

    解释器形态（默认，平时用）：child_exec = python/python.exe + agent/main.py
        - 改完代码直接打包，不用重建 exe
        - OTA 包 ~22 MB，完整包 ~198 MB（含 python/）

    冻结形态（发版/要摆脱解释器依赖时用）：child_exec = agent/maaeov-agent.exe
        - 需先 python scripts/build_agent.py --install
        - OTA 包 ~71 MB，完整包 ~192 MB（不含 python/）

切换只改 `interface.json` 的 `agent` 块——两个打包脚本都读这个块自动适配
（见 `package_full.py` 的 FROZEN 判断、`build_resource_zip.py` 的白名单）。

用法
----
    python scripts/agent_mode.py --show
    python scripts/agent_mode.py --python
    python scripts/agent_mode.py --exe
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IFACE = os.path.join(ROOT, 'interface.json')

# 两种形态的原文块：按字面替换，避免 json.dump 把整份 interface.json 重排（68 KB 的 diff）
EXE_BLOCK = '''  "agent": {
    "child_exec": "{PROJECT_DIR}/agent/maaeov-agent.exe",
    "child_args": []
  },'''

PY_BLOCK = '''  "agent": {
    "child_exec": "{PROJECT_DIR}/python/python.exe",
    "child_args": [
      "{PROJECT_DIR}/agent/main.py"
    ]
  },'''

AGENT_LOOSE = re.compile(r'  "agent"\s*:\s*\{.*?\n  \},', re.S)


def _read():
    with open(IFACE, encoding='utf-8') as f:
        return f.read()


def _mode_of(text: str) -> str:
    d = json.loads(text)
    exec_ = str((d.get('agent') or {}).get('child_exec') or '')
    # 注意：python.exe 也以 .exe 结尾，不能只看后缀
    return 'exe' if os.path.basename(exec_.replace('\\', '/')).lower() == 'maaeov-agent.exe' else 'python'


def show(text: str) -> None:
    d = json.loads(text)
    agent = d.get('agent') or {}
    mode = _mode_of(text)
    exe = os.path.join(ROOT, 'agent', 'maaeov-agent.exe')
    print(f'当前形态: {mode}')
    print(f'  child_exec: {agent.get("child_exec")}')
    print(f'  child_args: {agent.get("child_args")}')
    print(f'  agent/maaeov-agent.exe: {"存在 %.0f MB" % (os.path.getsize(exe) / 1024 / 1024) if os.path.isfile(exe) else "不存在（需 build_agent.py --install）"}')
    print(f'  python/: {"存在" if os.path.isdir(os.path.join(ROOT, "python")) else "不存在"}')
    print(f'  资源 OTA 包预计: {"~71 MB（含 exe）" if mode == "exe" else "~22 MB（含 agent/*.py）"}')


def switch(text: str, target: str) -> str:
    cur = _mode_of(text)
    if cur == target:
        print(f'已是 {target} 形态，无需改动')
        return text
    src, dst = (EXE_BLOCK, PY_BLOCK) if target == 'python' else (PY_BLOCK, EXE_BLOCK)
    if src in text:
        new = text.replace(src, dst, 1)
    else:
        # 格式被手工改过：退回正则整块替换，替换完再校验 JSON 可解析
        new = AGENT_LOOSE.sub(dst, text, count=1)
        if new == text:
            sys.exit('未能在 interface.json 中定位 agent 块，请手工检查')
    try:
        json.loads(new)
    except Exception as e:
        sys.exit(f'切换后 interface.json 不是合法 JSON（{e}），未写入')
    if target == 'exe' and not os.path.isfile(os.path.join(ROOT, 'agent', 'maaeov-agent.exe')):
        print('⚠️  agent/maaeov-agent.exe 不存在：打包前先跑 build_agent.py --install')
    if target == 'python' and not os.path.isdir(os.path.join(ROOT, 'python')):
        print('⚠️  python/ 不存在：解释器形态打包会缺主程序，需从运行目录复制回来')
    return new


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='切换 agent 入口形态')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--show', action='store_true', help='显示当前形态与可用产物')
    g.add_argument('--python', action='store_true', help='切到解释器形态（平时用）')
    g.add_argument('--exe', action='store_true', help='切到冻结 exe 形态（发版用）')
    args = ap.parse_args(argv)

    text = _read()
    if args.show:
        show(text)
        return 0

    target = 'exe' if args.exe else 'python'
    new = switch(text, target)
    if new != text:
        with open(IFACE, 'w', encoding='utf-8', newline='') as f:
            f.write(new)
        print(f'已切换到 {target} 形态：{IFACE}')
    show(new)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
