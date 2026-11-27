# -*- coding: utf-8 -*-
"""注册完整性回归（2026-11-27 新增，事故驱动）。

事故：`ruff check --fix` 把 `agent/main.py` 里「只为执行注册装饰器而 import」的三行
（crisis_mission / past_event / soc_actions）当成未使用导入删掉了。进程照常启动、
自检照常通过，但对应动作在框架侧变成 null —— 危机行动调令直接报
`Action is null`，往期活动与认知海域的自定义动作/识别全部消失。
静态扫描（verify_feature 第 2 段）只看源码里的装饰器，看不到 main.py 的导入图，
所以当时没拦住。

本测试补两道闸：
1. 凡是有 @AgentServer.custom_* 装饰器的模块，必须在 main.py 的注册导入块里出现；
2. 导入这些模块后，注册表必须覆盖 pipeline 里引用到的每个自定义动作/识别名。

两道都是硬失败——注册缺失属于「静默失效」，必须在提交前暴露。
"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
AGENT = os.path.join(ROOT, "agent")
PIPELINE = os.path.join(ROOT, "resource", "base", "pipeline")
if AGENT not in sys.path:
    sys.path.insert(0, AGENT)

DECORATOR_RE = re.compile(r"@AgentServer\.(custom_action|custom_recognition)\(\s*[\"']([^\"']+)[\"']")
IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z_][\w]*)\s*(?:#|$)", re.M)

#: 含注册装饰器但**有意**不被 main.py 导入的模块——目前只有官方模板示例
#: （my_reco.py 里的 MyCustomOCR 是 MaaFramework 文档示例，pipeline 不引用）。
#: 新增此类文件时确认「pipeline 真的不用」再加进来，否则应改成导入。
SAMPLE_MODULES = {"my_reco"}


def _registering_modules():
    """返回 {模块名: {动作/识别名}}，只收有注册装饰器的 agent 模块。"""
    found = {}
    for fn in sorted(os.listdir(AGENT)):
        if not fn.endswith(".py") or fn in ("main.py", "paths.py"):
            continue
        if fn[:-3] in SAMPLE_MODULES:
            continue
        text = open(os.path.join(AGENT, fn), encoding="utf-8").read()
        names = {m.group(2) for m in DECORATOR_RE.finditer(text)}
        if names:
            found[fn[:-3]] = names
    return found


def _main_imports():
    text = open(os.path.join(AGENT, "main.py"), encoding="utf-8").read()
    return set(IMPORT_RE.findall(text))


def _pipeline_custom_names():
    """pipeline 里引用的自定义动作/识别名（JSONC：先去行注释）。"""
    acts, recos = set(), set()
    if not os.path.isdir(PIPELINE):
        return acts, recos
    for fn in os.listdir(PIPELINE):
        if not fn.endswith(".json"):
            continue
        raw = open(os.path.join(PIPELINE, fn), encoding="utf-8").read()
        # 去掉整行注释即可满足本文件用途（自定义名不会跨行）
        raw = "\n".join(line for line in raw.splitlines() if not line.strip().startswith("//"))
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for node in (data or {}).values():
            if not isinstance(node, dict):
                continue
            action = node.get("action") or {}
            if isinstance(action, dict):
                name = (action.get("param") or {}).get("custom_action")
                if name:
                    acts.add(name)
            reco = node.get("recognition") or {}
            if isinstance(reco, dict):
                name = (reco.get("param") or {}).get("custom_recognition")
                if name:
                    recos.add(name)
    return acts, recos


class TestAgentRegistration(unittest.TestCase):
    def test_registering_modules_are_imported_by_main(self):
        imported = _main_imports()
        missing = sorted(set(_registering_modules()) - imported)
        self.assertEqual(
            missing, [],
            "以下模块含 @AgentServer 注册装饰器但没在 agent/main.py 里 import，"
            "其自定义动作/识别会在运行时变成 null：%s\n"
            "修法：在 main.py 的注册导入块补 `import <模块>  # noqa: F401`（noqa 不能省，"
            "否则 ruff --fix 会再删一次）" % missing,
        )

    def test_registry_covers_pipeline_names(self):
        import importlib

        from maa.agent.agent_server import AgentServer

        for mod in _registering_modules():
            importlib.import_module(mod)
        registered_actions = set(AgentServer._custom_action_holder)
        registered_recos = set(AgentServer._custom_recognition_holder)
        want_actions, want_recos = _pipeline_custom_names()

        self.assertEqual(sorted(want_actions - registered_actions), [],
                         "pipeline 引用了未注册的 custom_action")
        self.assertEqual(sorted(want_recos - registered_recos), [],
                         "pipeline 引用了未注册的 custom_recognition")


if __name__ == "__main__":
    unittest.main(verbosity=2)
