# -*- coding: utf-8 -*-
"""judge_integrity.py · 判分器（verifier/judge）完整性 pin 与复算前校验（2026-12-25）

问题（来自 2026-12 评测方法学：SWE-Bench Pro V2 / EvidenceQuest / Appen 六项）：
  复算只校验了「被判定单元」的摘要，却没有校验「判分器自身」——即跑重放用的
  chain.py / reconciler.py / dvef_unit.py 有没有被改过。只 pin 版本号（rule_version）
  不构成完整性校验：版本号是声明，声明可以被改；文件字节才是实物。

做法（侧车件，不改判定单元格式、不破坏既有签名与摘要）：
  - judge_manifest = 判分器文件的 sha256 清单（rule_id/rule_version + files{name: sha256}）
    + files_digest（对 files 的规范化 JSON 取 sha256）；
  - 复算前 verify_manifest() 逐个文件重算 sha256 与清单对拍：
      缺文件   → E-JUDGE-FILE-MISSING:<name>
      字节变了 → E-JUDGE-FILE-MISMATCH:<name>
      规则对不上 → E-JUDGE-RULE-MISMATCH
      清单被改 → E-JUDGE-DIGEST-MISMATCH
    任一不过 ⇒ 复算无效（dvef_unit.recompute 直接判 ok=False 且不重跑对照逻辑）。
  - 未提供 manifest 时诚实标 judge_integrity='unverified'，不假装校验过。

边界（诚实声明）：
  - 清单本身未签名：它防止「判分器被无意/顺手改掉」，不防「攻击者同时改判分器与清单」。
    后者的代价要由外部锚（独立持有的清单摘要/回执）抬高，本模块不宣称做到。
  - 清单只覆盖代码文件；规范正文（DVEF-001 判定依据格式 md）是否纳入由调用方决定。
"""
import argparse
import hashlib
import io
import json
import os
import sys

import reconciler

SCHEMA = 'anima-judge-manifest/v1'
HERE = os.path.dirname(os.path.abspath(__file__))
# 判分器 = 真正跑判定的那几个文件；judge_integrity.py 自身也入清单（看门人自己也要有人看）
DEFAULT_FILES = ('chain.py', 'reconciler.py', 'dvef_unit.py', 'judge_integrity.py')


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _files_digest(files):
    src = json.dumps(files, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return 'sha256:' + hashlib.sha256(src.encode('utf-8')).hexdigest()


def build_manifest(base_dir=None, files=DEFAULT_FILES, created_at=None):
    """生成判分器完整性清单（不写盘；由调用方决定落盘位置）。"""
    base = base_dir or HERE
    entries = {}
    for name in files:
        p = os.path.join(base, name)
        if not os.path.isfile(p):
            raise FileNotFoundError('E-JUDGE-FILE-MISSING:%s' % name)
        entries[name] = file_sha256(p)
    return {
        'schema': SCHEMA,
        'rule_id': reconciler.RULE_ID,
        'rule_version': reconciler.RULE_VERSION,
        'spec': 'DVEF-001',
        'spec_version': '0.4',
        'files': entries,
        'files_digest': _files_digest(entries),
        'created_at': created_at,
    }


def verify_manifest(manifest, base_dir=None, rule_id=None, rule_version=None):
    """复算前校验：清单结构 → 清单自摘要 → 规则标 → 逐文件对拍。

    返回 {'ok': bool, 'problems': [...], 'checked': {name: {want, got, ok}}}。
    """
    base = base_dir or HERE
    problems = []
    if not isinstance(manifest, dict):
        return {'ok': False, 'problems': ['E-JUDGE-MANIFEST-INVALID'], 'checked': {}}
    if manifest.get('schema') != SCHEMA:
        problems.append('E-JUDGE-MANIFEST-SCHEMA')
    files = manifest.get('files')
    if not isinstance(files, dict) or not files:
        problems.append('E-JUDGE-MANIFEST-FILES')
        files = {}
    else:
        if _files_digest(files) != manifest.get('files_digest'):
            problems.append('E-JUDGE-DIGEST-MISMATCH')
    want_rule = rule_id or reconciler.RULE_ID
    want_ver = rule_version or reconciler.RULE_VERSION
    if manifest.get('rule_id') != want_rule or manifest.get('rule_version') != want_ver:
        problems.append('E-JUDGE-RULE-MISMATCH')

    checked = {}
    for name in sorted(files):
        p = os.path.join(base, name)
        if not os.path.isfile(p):
            problems.append('E-JUDGE-FILE-MISSING:%s' % name)
            checked[name] = {'want': files[name], 'got': None, 'ok': False}
            continue
        got = file_sha256(p)
        ok = (got == files[name])
        if not ok:
            problems.append('E-JUDGE-FILE-MISMATCH:%s' % name)
        checked[name] = {'want': files[name], 'got': got, 'ok': ok}
    return {'ok': not problems, 'problems': problems, 'checked': checked}


def main():
    ap = argparse.ArgumentParser(description='判分器完整性清单：生成 / 校验')
    ap.add_argument('--emit', metavar='OUT', nargs='?', const='judge_manifest.json',
                    help='生成清单并写入文件（默认 judge_manifest.json）')
    ap.add_argument('--verify', metavar='MANIFEST', help='按清单校验当前判分器文件')
    ap.add_argument('--dir', default=None, help='判分器目录（默认本文件所在目录）')
    ap.add_argument('--files', default=','.join(DEFAULT_FILES), help='逗号分隔的入清单文件名')
    a = ap.parse_args()
    base = a.dir or HERE
    if a.emit:
        m = build_manifest(base_dir=base, files=tuple(x.strip() for x in a.files.split(',') if x.strip()))
        with io.open(a.emit, 'w', encoding='utf-8') as f:
            f.write(json.dumps(m, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
        print('judge manifest written: %s  files=%d  digest=%s' % (a.emit, len(m['files']), m['files_digest']))
        return 0
    if a.verify:
        m = json.loads(io.open(a.verify, encoding='utf-8').read())
        v = verify_manifest(m, base_dir=base)
        print('judge integrity: %s' % ('OK' if v['ok'] else 'FAIL'))
        for name, c in v['checked'].items():
            print('  %s %s  %s' % ('ok  ' if c['ok'] else 'FAIL', name, (c['got'] or '')[:16]))
        if v['problems']:
            print('problems: ' + ', '.join(v['problems']))
        return 0 if v['ok'] else 2
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
