"""构建脚本共用的输出目录解析（2026-11-27 新增）。

背景：产物原先固定写到 <项目根>/dist。本机需要统一落到运行目录
（D:\\自动化游戏\\MaaEOV），但仓库要能被克隆到任意路径使用，所以路径
不写死在代码里，按下面优先级解析：

    1) 命令行 --out DIR / --out=DIR
    2) 环境变量 MAAEOV_OUT
    3) 项目根下 build.local.json 的 {"out": "..."}（本机专用，已 gitignore）
    4) 兜底 <项目根>/dist（保持原有行为，克隆即可用，不依赖任何本机文件）

相对路径一律按项目根解析，不受当前工作目录影响；目录不存在会自动创建。
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, 'build.local.json')
ENV_KEY = 'MAAEOV_OUT'
DEFAULT_REL = 'dist'


def pop_out_arg(argv):
    """从 argv 中摘出 --out，返回 (out_value_or_None, 剩余 argv)。"""
    out = None
    rest = [argv[0]] if argv else []
    i = 1 if argv else 0
    while i < len(argv):
        a = argv[i]
        if a == '--out':
            if i + 1 >= len(argv):
                raise SystemExit('--out 需要一个目录参数，例如：--out "D:\\自动化游戏\\MaaEOV"')
            out = argv[i + 1]
            i += 2
            continue
        if a.startswith('--out='):
            out = a.split('=', 1)[1]
            i += 1
            continue
        rest.append(a)
        i += 1
    return out, rest


def _read_local_config():
    if not os.path.isfile(CONFIG_FILE):
        return None
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            obj = json.load(f)
    except Exception as e:
        raise SystemExit('build.local.json 解析失败（%r），请修正或删除该文件' % (e,)) from e
    out = obj.get('out') if isinstance(obj, dict) else None
    return out or None


def resolve_out_dir(cli_out=None):
    """返回 (绝对路径, 来源说明)。调用方负责 mkdir。"""
    for value, source in ((cli_out, '--out'),
                          (os.environ.get(ENV_KEY), ENV_KEY),
                          (_read_local_config(), 'build.local.json')):
        if value:
            path = value if os.path.isabs(value) else os.path.join(ROOT, value)
            return os.path.normpath(path), source
    return os.path.join(ROOT, DEFAULT_REL), '默认 dist'
