# -*- coding: utf-8 -*-
"""程序根目录解析（2026-11-27 新增，为 PyInstaller 冻结态服务）。

agent/ 下有多处要读 `resource/`、`config/`、`debug/`，原先各自用
`dirname(dirname(__file__))` 推导。冻结成 exe 后这条路径失效：

    onefile 模式下 `__file__` 指向临时解包目录（_MEIxxxx，进程退出即删），
    按它推导会变成「在临时目录里找 config/instances」——配置读不到、
    证据图写到临时目录然后随进程消失，且没有任何报错。

统一走 `program_root()`：

    源码形态（python agent/main.py）  -> agent/ 的上一级 = 项目根
    冻结形态（agent/maaeov-agent.exe）-> exe 所在目录的上一级 = 程序根

两种形态下返回值都指向「放 config/ resource/ 的那一级」。
"""
import os
import sys


def program_root() -> str:
    """返回程序根目录（绝对路径）。"""
    if getattr(sys, "frozen", False):
        # exe 固定位于 <程序根>/agent/ 下，故取其父目录的父目录
        return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
