import json
import os
import sys
import zipfile

# 资源 OTA 包构建（参照 Maadori 拆包发版规范，2026-10-05 适配 MaaEOV）
#
# 关键约束（MaaEOV 与 Maadori 同宿主 MFAAvalonia，GitHub 源「检查更新」恒为全量更新）：
#   1. 全量更新会无条件删除用户侧 resource/ 与 agent/，再按包内容复制。
#      → 本包【必须含完整 agent/】，否则会把用户 agent/ 删空、程序失效。
#   2. 本包【绝不含 MFA 程序文件】（exe/dll/runtimes/libs/python/plugins 等），
#      否则触发 MFA「二合一」：运行时 exe 改名 .backupMFA、主入口判成 MFAAvalonia.exe、
#      用户 config 被覆盖，旧版还会卡 70% 回滚。
#   3. 包名带 win-x64 → MFA GetAssetPriority 给 100 分，稳定胜出「检查更新」，
#      完整包（无平台词）0 分不会被误选。
#
# 内容：根 interface.json + resource/ + agent/（排除字节码/缓存/运行期产物）。

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 本脚本在 <root>/scripts/ 下
IFACE = json.load(open(os.path.join(ROOT, 'interface.json'), encoding='utf-8'))
VER = IFACE['version']

# 冻结态护栏：interface.json 指向 agent/*.exe 时，包里必须真的带上这个 exe。
# 资源包走的是「全量删除 + 复制」，漏掉 exe 等于把用户 agent/ 清空后什么都不放回去。
AGENT_CHILD = str((IFACE.get('agent') or {}).get('child_exec') or '')
# 注意：解释器形态的 python.exe 也以 .exe 结尾，冻结态用 basename 精确判断
_AGENT_BASENAME = os.path.basename(AGENT_CHILD.replace('\\', '/')).lower()
IS_FROZEN = _AGENT_BASENAME.endswith('.exe') and _AGENT_BASENAME != 'python.exe'
if IS_FROZEN:
    _rel = AGENT_CHILD.replace('{PROJECT_DIR}/', '').replace('\\', '/')
    if not os.path.isfile(os.path.join(ROOT, *_rel.split('/'))):
        raise SystemExit('agent exe 缺失：%s\n  先跑 python scripts\\build_agent.py --install 再打包' % _rel)

# 输出目录：--out > MAAEOV_OUT > build.local.json > 默认 <root>/dist（与完整包同目录）
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from build_common import pop_out_arg, resolve_out_dir  # noqa: E402

_CLI_OUT, _ = pop_out_arg(sys.argv)
OUT_DIR, OUT_SRC = resolve_out_dir(_CLI_OUT)
os.makedirs(OUT_DIR, exist_ok=True)
OUT = os.path.join(OUT_DIR, 'MaaEOV-%s-resource-win-x64.zip' % VER)
print('输出目录: %s（来源：%s）' % (OUT_DIR, OUT_SRC))

# 排除目录：原始素材截图源 / 字节码缓存 / 运行期产物 / 版本控制 / 运行时配置
EXCLUDE_DIRS = {
    'resource/base/image/SeaOfCognition/raw',  # 裁模板用的源图，不随包分发
    '__pycache__', 'debug', 'logs', 'temp', 'backup', '.git', '.workbuddy',
}
# 排除文件
EXCLUDE_FILES = {'resource/mfa_layout.json'}
# 排除后缀
EXCLUDE_SUFFIXES = ('.pyc', '.bak')

# 清单路径（P0-1）：agent 启动自检据此判断 pipeline 是否被清空；
# verify_feature 第 15 段校验哈希；不要在源树里长期保留该文件（仅存在于包内）。
MANIFEST_REL = 'resource/base/pipeline/.manifest.json'


def _sha256(fp):
    import hashlib
    h = hashlib.sha256()
    with open(fp, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _pipeline_manifest():
    d = os.path.join(ROOT, 'resource', 'base', 'pipeline')
    files = {}
    for f in sorted(os.listdir(d)):
        if f.endswith('.json'):
            files['resource/base/pipeline/' + f] = _sha256(os.path.join(d, f))
    return {'version': VER, 'files': files}



def should_skip(rel):
    rel = rel.replace('\\', '/')
    if rel in EXCLUDE_FILES:
        return True
    # 解释器形态下 agent/*.exe 是上一次冻结留下的死重（50 MB），不随包分发
    if not IS_FROZEN and rel.startswith('agent/') and rel.lower().endswith('.exe'):
        return True
    for d in EXCLUDE_DIRS:
        if rel == d or rel.startswith(d + '/'):
            return True
    if rel.endswith(EXCLUDE_SUFFIXES):
        return True
    return False


if os.path.exists(OUT):
    os.remove(OUT)

count = 0
with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as z:
    # 根 interface.json
    z.write(os.path.join(ROOT, 'interface.json'), 'interface.json')
    count += 1
    # resource/ + agent/（不含程序文件；agent/ 必须完整）
    for base in ('resource', 'agent'):
        bd = os.path.join(ROOT, base)
        if not os.path.isdir(bd):
            continue
        for dp, dn, fn in os.walk(bd):
            dn[:] = [d for d in dn
                     if not should_skip(os.path.relpath(os.path.join(dp, d), ROOT).replace('\\', '/'))]
            for f in fn:
                fp = os.path.join(dp, f)
                rel = os.path.relpath(fp, ROOT).replace('\\', '/')
                if should_skip(rel):
                    continue
                z.write(fp, rel)
                count += 1

    # pipeline 清单（包内生成，不入源树）
    z.writestr(MANIFEST_REL, json.dumps(_pipeline_manifest(), ensure_ascii=False, indent=1))
    count += 1

sz = os.path.getsize(OUT)
print("DONE entries=%d size=%.2f MB" % (count, sz / 1024 / 1024))
print("OUT=", OUT)

# ---- 安全复核：绝不能含 MFA 程序文件，必须含 interface.json / resource/ / agent/ ----
# 2026-11-27：agent 改为冻结 exe 后，agent 目录里的 .exe 是**必需项**，
# 不能再用「含 .exe 即泄漏」一刀切——改为白名单放行 interface.json 声明的那个 exe。
ALLOWED_EXE = ''
if IS_FROZEN:
    ALLOWED_EXE = AGENT_CHILD.replace('{PROJECT_DIR}/', '').replace('\\', '/').lower()

PROGRAM_MARKERS = ('runtimes/', 'libs/', 'plugins/', 'python/',
                   'MaaEOV.exe', 'MaaEOV.desktop', 'uiohook', 'MFAAvalonia', 'av_libglesv2')


def is_leak(name):
    low = name.lower()
    if ALLOWED_EXE and low == ALLOWED_EXE:
        return False
    if any(m.lower() in low for m in PROGRAM_MARKERS):
        return True
    return low.endswith('.exe') or low.endswith('.dll')


with zipfile.ZipFile(OUT) as z:
    names = z.namelist()
    lower_names = {n.lower(): n for n in names}
    leaks = [n for n in names if is_leak(n)]
    has_iface = 'interface.json' in names
    has_resource = any(n.startswith('resource/') for n in names)
    has_agent = any(n.startswith('agent/') for n in names)
    has_entry = ('agent/main.py' in names) or bool(ALLOWED_EXE and ALLOWED_EXE in lower_names)
    has_manifest = MANIFEST_REL in names
    print("  复核：leak=%s iface=%s resource=%s agent=%s entry=%s manifest=%s" %
          (leaks if leaks else '无', has_iface, has_resource, has_agent,
           has_entry, has_manifest))
    if leaks:
        raise SystemExit("资源包泄漏了 MFA 程序文件，已中止上传：%s" % leaks)
    if not (has_iface and has_resource and has_agent):
        raise SystemExit("资源包缺少必含项（interface/resource/agent）")
    if not has_entry:
        raise SystemExit("资源包缺少 agent 入口（agent/main.py 或 interface.json 声明的 exe）"
                         " —— 全量更新会清空用户 agent/，程序将失效")
    if not has_manifest:
        raise SystemExit("资源包缺少 pipeline 清单（agent 启动自检与 verify 第 15 段依赖它）")
