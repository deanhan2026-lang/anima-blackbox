# -*- coding: utf-8 -*-
"""用 Git Data API 推送（git 长连接被切断时的兜底）

git 的 HTTPS 通道对 GitHub 断连时（OpenSSL eof / schannel abrupt /
EXIT=124 超时），改走 gh api 走 Git Data API：

    POST /git/blobs   逐文件（base64）
    POST /git/trees   带 base_tree
    POST /git/commits 带 parents=[远端 HEAD]
    PATCH /git/refs/heads/master

校验铁律：构造出的 tree sha 必须等于本地 `git rev-parse HEAD^{tree}`，
否则说明字节不等价，不许推。

用法：
    python3 -X utf8 scripts/push_via_gh_api.py [repo]
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time

REPO = 'deanhan2026-lang/anima-blackbox'
API = 'repos/deanhan2026-lang/anima-blackbox'
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
# Windows 下 /tmp 不存在，统一走系统临时目录
TMP = tempfile.gettempdir()


def gh(*args, retries=4):
    """调 gh api，带退避重试（网络会抖）。"""
    last = ''
    for i in range(retries):
        r = subprocess.run(['gh', 'api'] + list(args),
                           capture_output=True, text=True, encoding='utf-8')
        if r.returncode == 0:
            return r.stdout
        last = (r.stderr or r.stdout).strip()
        wait = 3 * (i + 1)
        print('    retry %d/%d after %ds: %s' % (i + 1, retries, wait, last[:120]))
        time.sleep(wait)
    raise RuntimeError(last)


def local_files():
    """本地文件集（排除 .git / __pycache__ / 构建产物）。"""
    out = {}
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'build', 'dist')
                   and not d.endswith('.egg-info')]
        for fn in files:
            p = os.path.relpath(os.path.join(root, fn), ROOT).replace('\\', '/')
            out[p] = os.path.join(root, fn)
    return out


def main():
    global API, REPO
    if len(sys.argv) > 1:
        REPO = sys.argv[1]
        API = 'repos/' + REPO

    remote_sha = json.loads(gh(f'{API}/git/refs/heads/master'))['object']['sha']
    base_tree = json.loads(gh(f'{API}/git/commits/{remote_sha}'))['tree']['sha']
    print('remote head : %s' % remote_sha[:7])
    print('base tree   : %s' % base_tree[:7])

    # 只上传内容有变化的 blob（按内容寻址，重复上传不会浪费）
    remote_blobs = {}
    for e in json.loads(gh(f'{API}/git/trees/{base_tree}?recursive=1'))['tree']:
        if e['type'] == 'blob':
            remote_blobs[e['path']] = e['sha']

    local = local_files()
    entries = []
    for path in sorted(local):
        data = open(local[path], 'rb').read()
        blob = json.loads(gh('-X', 'POST', f'{API}/git/blobs',
                             '-f', 'content=' + base64.b64encode(data).decode(),
                             '-f', 'encoding=base64'))
        if remote_blobs.get(path) != blob['sha']:
            entries.append({'path': path, 'mode': '100644',
                            'type': 'blob', 'sha': blob['sha']})
            print('  changed  %s' % path)
        else:
            print('  same     %s' % path)

    payload = {'base_tree': base_tree, 'tree': entries}
    tree_file = os.path.join(TMP, '_tree.json')
    open(tree_file, 'w').write(json.dumps(payload))
    tree_sha = json.loads(gh('-X', 'POST', f'{API}/git/trees',
                             '--input', tree_file))['sha']
    print('new tree   : %s' % tree_sha[:7])

    # 校验铁律：tree 必须与本地 git tree 字节等价
    local_tree = subprocess.run(['git', 'rev-parse', 'HEAD^{tree}'],
                                capture_output=True, text=True,
                                encoding='utf-8', cwd=ROOT).stdout.strip()
    if local_tree != tree_sha:
        print('\nABORT: tree 不等价，拒绝推送')
        print('  local  %s' % local_tree)
        print('  remote %s' % tree_sha)
        return 1
    print('tree == local git tree  [字节等价校验通过]')

    msg = subprocess.run(['git', 'log', '-1', '--pretty=%B', 'HEAD'],
                         capture_output=True, text=True,
                         encoding='utf-8', cwd=ROOT).stdout
    cjson = {'message': msg, 'tree': tree_sha, 'parents': [remote_sha]}
    commit_file = os.path.join(TMP, '_commit.json')
    open(commit_file, 'w').write(json.dumps(cjson))
    commit_sha = json.loads(gh('-X', 'POST', f'{API}/git/commits',
                               '--input', commit_file))['sha']
    print('new commit : %s' % commit_sha[:7])

    ref = json.loads(gh('-X', 'PATCH', f'{API}/git/refs/heads/master',
                        '-f', 'sha=' + commit_sha, '-F', 'force=false'))
    print('ref updated: %s' % ref['object']['sha'][:7])
    return 0


if __name__ == '__main__':
    sys.exit(main())
