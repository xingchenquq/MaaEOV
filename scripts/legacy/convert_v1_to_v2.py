#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 pipeline 里残留的 v1 平铺识别写法收敛为 v2 对象写法。

背景：MaaFW 自 4.4 起同时支持 v1/v2，本项目**统一用 v2**
（`"recognition": {"type": ..., "param": {...}}`）。v1 字符串写法不但与既有风格不一致，
还会让 verify_feature.py 第 6/7 段（template 存在性、custom 注册核对）因
`isinstance(rec, dict)` 判断而**静默跳过**，等于漏检。

转换规则（仅动 recognition，action 的字符串写法需手工处理）：
    "recognition": "DirectHit"
    "roi": [0, 0, 1, 1]
  →
    "recognition": {"type": "DirectHit", "param": {"roi": [0, 0, 1, 1]}}

实现要点：
  - 文本级改写，保留注释、字段顺序、CRLF 行尾（读写都必须 newline=''，
    否则 CRLF 会被归一成 LF，diff 变成整文件重写）；
  - 改完用归一化语义比对（v1/v2 都折算成 v2 形态）确认零语义变化，不通过则中止。

用法：
    python scripts/legacy/convert_v1_to_v2.py --dry-run   # 只预览，输出到 .conv-preview/
    python scripts/legacy/convert_v1_to_v2.py --apply     # 就地改写
    python scripts/legacy/convert_v1_to_v2.py --apply --dir 某目录
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DEFAULT_DIR = os.path.join(ROOT, 'resource', 'base', 'pipeline')
ROI_RE = re.compile(r'"roi"\s*:\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]')

REC_FIELDS = {'expected', 'roi', 'roi_offset', 'template', 'threshold', 'method', 'count',
              'detector', 'ratio', 'green_mask', 'lower', 'upper', 'connected', 'order_by',
              'index', 'model', 'labels', 'custom_recognition', 'custom_recognition_param'}
ACT_FIELDS = {'target', 'target_offset', 'begin', 'end', 'duration', 'end_hold', 'key',
              'input_text', 'package', 'exec', 'args', 'cmd', 'custom_action',
              'custom_action_param', 'swipes', 'only_hover', 'contact', 'pressure'}


def mask(text):
    """注释与字符串内容替换成空格（长度不变），用于结构扫描。"""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            while i < n and text[i] not in '\r\n':
                out[i] = ' '
                i += 1
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            out[i] = out[i + 1] = ' '
            i += 2
            while i + 1 < n and not (text[i] == '*' and text[i + 1] == '/'):
                out[i] = ' '
                i += 1
            if i + 1 < n:
                out[i] = out[i + 1] = ' '
            i += 2
        elif c == '"':
            i += 1
            while i < n:
                if text[i] == '\\':
                    out[i] = ' '
                    if i + 1 < n:
                        out[i + 1] = ' '
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                out[i] = ' '
                i += 1
        else:
            i += 1
    return ''.join(out)


def node_spans(text):
    """返回根对象下每个节点 body 的 (open, close) 偏移（深度 2 的对象）。"""
    m = mask(text)
    depth = 0
    stack = []
    spans = []
    for i, c in enumerate(m):
        if c == '{':
            depth += 1
            stack.append((i, depth))
        elif c == '}':
            if stack:
                start, d = stack.pop()
                if d == 2:
                    spans.append((start, i))
            depth -= 1
    return spans


def rewrite(text):
    """返回 (新文本, 改写节点数, 跳过节点信息列表)。

    只在节点级识别字段仅含 roi（或完全没有）时自动改写；
    带 expected / template / threshold 等字段的节点需手工搬进 param，这里跳过不动。
    """
    nl = '\r\n' if '\r\n' in text else '\n'
    edits = []
    skipped = []
    extra_fields = REC_FIELDS - {'roi'}
    for start, end in node_spans(text):
        body = text[start:end]
        mrec = re.search(r'"recognition"\s*:\s*"([A-Za-z]+)"', body)
        if mrec:
            rtype = mrec.group(1)
            others = sorted({k for k in extra_fields
                             if re.search(r'"%s"\s*:' % re.escape(k), body)})
            if others:
                # 节点名紧跟在 body 的 '{' 之前
                key_matches = list(re.finditer(r'"([^"]+)"\s*:\s*$', text[:start]))
                name = key_matches[-1].group(1) if key_matches else '?'
                skipped.append((name, rtype, others))
            else:
                line_start = body.rfind('\n', 0, mrec.start()) + 1
                indent = body[line_start:mrec.start()]

                mroi = ROI_RE.search(body)
                if mroi:
                    flat = [g for g in mroi.groups()]
                    roi_lines = [f'{indent}            {v},' for v in flat[:-1]]
                    roi_lines.append(f'{indent}            {flat[-1]}')
                    new_rec = nl.join([
                        '"recognition": {',
                        f'{indent}    "type": "{rtype}",',
                        f'{indent}    "param": {{',
                        f'{indent}        "roi": [',
                        *roi_lines,
                        f'{indent}        ]',
                        f'{indent}    }}',
                        f'{indent}}}',
                    ])
                else:
                    new_rec = nl.join([
                        '"recognition": {',
                        f'{indent}    "type": "{rtype}"',
                        f'{indent}}}',
                    ])

                edits.append((start + mrec.start(), start + mrec.end(), new_rec, 'rec'))
                if mroi:
                    rs = start + mroi.start()
                    ls = text.rfind('\n', 0, rs) + 1
                    le = text.find('\n', start + mroi.end())
                    le = len(text) if le == -1 else le + 1
                    edits.append((ls, le, '', 'drop'))

        # action 字符串：仅当节点级没有动作参数时可无损转换
        mact = re.search(r'"action"\s*:\s*"([A-Za-z]+)"', body)
        if mact:
            a_others = sorted({k for k in ACT_FIELDS
                               if re.search(r'"%s"\s*:' % re.escape(k), body)})
            if a_others:
                key_matches = list(re.finditer(r'"([^"]+)"\s*:\s*$', text[:start]))
                name = key_matches[-1].group(1) if key_matches else '?'
                skipped.append((name, 'action:' + mact.group(1), a_others))
            else:
                a_line = body.rfind('\n', 0, mact.start()) + 1
                a_indent = body[a_line:mact.start()]
                new_act = nl.join([
                    '"action": {',
                    f'{a_indent}    "type": "{mact.group(1)}"',
                    f'{a_indent}}}',
                ])
                edits.append((start + mact.start(), start + mact.end(), new_act, 'rec'))

    edits.sort(key=lambda x: x[0], reverse=True)
    out = text
    count = 0
    for s, e, rep, kind in edits:
        out = out[:s] + rep + out[e:]
        if kind == 'rec':
            count += 1
    return out, count, skipped


def strip_jsonc(src):
    """去注释 + 去尾逗号，用于语义校验。"""
    out = []
    i, n = 0, len(src)
    ins = False
    q = ''
    while i < n:
        c = src[i]
        nx = src[i + 1] if i + 1 < n else ''
        if ins:
            out.append(c)
            if c == '\\':
                out.append(nx)
                i += 2
                continue
            if c == q:
                ins = False
            i += 1
            continue
        if c in '"\'':
            ins = True
            q = c
            out.append(c)
            i += 1
            continue
        if c == '/' and nx == '/':
            while i < n and src[i] not in '\r\n':
                i += 1
            continue
        if c == '/' and nx == '*':
            i += 2
            while i + 1 < n and not (src[i] == '*' and src[i + 1] == '/'):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return re.sub(r',(\s*[}\]])', r'\1', ''.join(out))


def canon(node):
    """归一化成 v2 形态，用于比对改写前后语义。"""
    node = dict(node)
    rec = node.get('recognition', 'DirectHit')
    if isinstance(rec, str):
        param = {k: node.pop(k) for k in list(node) if k in REC_FIELDS}
        node['recognition'] = {'type': rec, 'param': param}
    else:
        node['recognition'] = {'type': rec.get('type', 'DirectHit'), 'param': rec.get('param', {})}
    act = node.get('action')
    if isinstance(act, str):
        node['action'] = {'type': act, 'param': {}}
    elif isinstance(act, dict):
        node['action'] = {'type': act.get('type'), 'param': act.get('param', {})}
    return node


def main():
    ap = argparse.ArgumentParser(description='v1 平铺识别写法 → v2 对象写法')
    ap.add_argument('--dir', default=DEFAULT_DIR, help='pipeline 目录')
    ap.add_argument('--apply', action='store_true', help='就地改写（默认只预览）')
    ap.add_argument('--dry-run', action='store_true', help='与默认行为一致，便于显式声明')
    args = ap.parse_args()

    preview_dir = os.path.join(ROOT, '.conv-preview')
    if not args.apply:
        os.makedirs(preview_dir, exist_ok=True)

    total = 0
    skipped_all = []
    for fn in sorted(os.listdir(args.dir)):
        if not fn.endswith('.json'):
            continue
        path = os.path.join(args.dir, fn)
        src = open(path, encoding='utf-8', newline='').read()
        new, cnt, skipped = rewrite(src)
        if skipped:
            skipped_all += [(fn, *s) for s in skipped]
        if cnt == 0:
            continue

        old_json = json.loads(strip_jsonc(src))
        new_json = json.loads(strip_jsonc(new))
        assert list(old_json) == list(new_json), f'{fn}: 节点顺序变了'
        for k in old_json:
            assert canon(old_json[k]) == canon(new_json[k]), f'{fn}: {k} 语义变了'

        total += cnt
        print(f'{fn}: 改写 {cnt} 处，语义校验通过')
        if args.apply:
            open(path, 'w', encoding='utf-8', newline='').write(new)
        else:
            open(os.path.join(preview_dir, fn), 'w', encoding='utf-8', newline='').write(new)

    if skipped_all:
        print(f'\n跳过 {len(skipped_all)} 个节点（识别字段不止 roi，需手工搬进 param）：')
        for fn, name, rtype, fields in skipped_all:
            print(f'  {fn} 节点 {name}（{rtype}）：{", ".join(fields)}')

    print(f'合计 {total} 处' + ('（已应用）' if args.apply else '（预览未动原文件）'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
