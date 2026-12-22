"""Compare fresh single-model responses with the real AgentDuo workflow."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import threading
from time import monotonic
from uuid import uuid4

from score import BUGS, score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'src'))
import agents
import room


def single(task):
    with tempfile.TemporaryDirectory(prefix='solo-bench-') as work:
        sid, answer = agents.invoke('codex', None, False, task, work, threading.Event(),
                                    **agents.DEFAULT_SETTINGS['codex'])
    return dict(answer=answer, calls={'codex':1,'agy':0}, sessions={'codex':sid}, status='returned')


def duo(task):
    result = subprocess.run([str(ROOT/'duo'), 'run', '--lead', 'codex'],
                            cwd=ROOT, input=task.encode(), capture_output=True)
    diagnostic = result.stderr.decode(errors='replace')
    match = re.search(r'^AgentDuo ([a-f0-9-]{36})$', diagnostic, re.M)
    if not match:
        raise RuntimeError(diagnostic[-800:] or 'Duo 未返回任务 ID')
    d = room.load(match[1])
    calls = {k:sum(m['who']==k for m in d['exchanges']) for k in agents.NAMES}
    deliveries = [m['text'] for m in d['messages'] if m['stage'] in ('综合交付','修订交付')]
    record = dict(taskId=d['id'],status=d['status'],calls=calls,sessions=d['sessions'])
    if result.returncode or d['status'] not in ('done','attention') or not deliveries:
        return dict(record,error=d['detail'])
    return dict(record,answer=deliveries[-1],firstDelivery=deliveries[0])


def report(raw):
    return {name:score(row['answer']) if 'answer' in row else {'error':row.get('error','未完成')}
            for name,row in raw['runs'].items()}


def main():
    p = argparse.ArgumentParser(description='不带参数仅显示说明。--run 消耗双方账号额度，--replay 离线复算。')
    choice = p.add_mutually_exclusive_group()
    choice.add_argument('--run',action='store_true',help='执行一组真实对照，共调用 9 或 11 次')
    choice.add_argument('--replay',type=Path,help='从一份 result.json 离线复算')
    args = p.parse_args()
    if args.replay:
        raw = json.loads(args.replay.read_text())
        print(json.dumps(report(raw),ensure_ascii=False,indent=2))
        return
    if not args.run:
        p.print_help()
        return
    os.umask(0o077)
    prompt = (HERE/'task.txt').read_bytes()
    path = HERE/'runs'/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:6])
    path.mkdir(parents=True)
    raw = dict(prompt=prompt.decode(),prompt_sha256=sha256(prompt).hexdigest(),
               scorer_sha256=sha256((HERE/'score.py').read_bytes()).hexdigest(),bugs=BUGS,runs={})
    order = ['single','duo']
    random.SystemRandom().shuffle(order)
    print(path,order,flush=True)
    for name in order:
        print('开始',name,flush=True)
        start = monotonic()
        try:
            row = {'duo':duo,'single':single}[name](raw['prompt'])
        except Exception as error:
            row = {'error':str(error)}
        row['seconds'] = round(monotonic()-start,2)
        raw['runs'][name] = row
        raw['scores'] = report(raw)
        (path/'result.json').write_text(json.dumps(raw,ensure_ascii=False,indent=2))
        print(name, row['seconds'],raw['scores'][name],flush=True)
    if any('error' in row for row in raw['runs'].values()):
        return 1
    from report import make_report
    target = path / '对照结果.md'
    target.write_text(make_report(path / 'result.json'))
    print(target)
    return 0


if __name__ == '__main__':
    sys.exit(main())
