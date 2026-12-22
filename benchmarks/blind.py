"""Compare two final answers to a self-contained task. Only --run calls the CLIs."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import random
from statistics import median
from time import monotonic
from uuid import uuid4

from compare import HERE, duo, single

BASE = HERE / 'blind-runs'
LABEL = {'single': '单 Codex', 'duo': 'Duo', 'tie': '同样好', 'neither': '都不合格'}


def run(task):
    if not task.strip() or '\0' in task:
        raise ValueError('请使用非空 UTF-8 纯文本题面。')
    path = BASE / uuid4().hex[:12]
    path.mkdir(parents=True, mode=0o700)
    rng = random.SystemRandom()
    providers = {'single': single, 'duo': duo}
    order = rng.sample(list(providers), 2)
    mapping = dict(zip('AB', rng.sample(list(providers), 2)))
    runs = {}
    data = dict(mapping=mapping, prompt=task, key=sha256(task.encode()).hexdigest(), runs=runs)
    print('盲评编号', path.name, flush=True)
    for i, name in enumerate(order, 1):
        print(f'正在取得第 {i} 份答复…', flush=True)
        start = monotonic()
        try:
            row = providers[name](task)
        except Exception as exc:
            row = dict(error=str(exc))
        row['seconds'] = round(monotonic() - start, 2)
        runs[name] = row
        (path / '.record.json').write_text(json.dumps(data, ensure_ascii=False, indent=2))
        if 'error' in row:
            raise ValueError(f"{LABEL[name]} 未完成，本组不判胜负。{row['error']}")
    parts = ['【任务】', task]
    for letter, name in mapping.items():
        parts += ['【答复 ' + letter + '】', runs[name]['answer']]
    target = path / 'AB.txt'
    target.write_text('\n\n'.join(parts) + '\n')
    print('先阅读两份答复', target)
    print(f'再运行 /usr/bin/python3 -B benchmarks/blind.py --vote {path.name} A')
    print('末尾可选 A、B、tie（同样好）、neither（都不合格）。')
    return path


def vote(uid, choice):
    if len(uid) != 12 or any(c not in '0123456789abcdef' for c in uid):
        raise ValueError('请使用运行时显示的 12 位编号。')
    if choice not in ('A', 'B', 'tie', 'neither'):
        raise ValueError('选择 A、B、tie 或 neither。')
    path = BASE / uid
    if not (path / 'AB.txt').is_file():
        raise ValueError('没有找到完整对照。')
    data = json.loads((path / '.record.json').read_bytes())
    with (path / 'vote.txt').open('x') as f:
        f.write(choice)
    for letter, name in data['mapping'].items():
        row = data['runs'][name]
        print(letter, LABEL[name], f"{row['seconds']:.2f} 秒", sum(row['calls'].values()), '轮')


def summary():
    votes = {}
    unfinished = waiting = 0
    for path in sorted(BASE.glob('*/.record.json')):
        data = json.loads(path.read_bytes())
        if not (path.parent / 'AB.txt').exists():
            unfinished += 1
            continue
        ballot = path.parent / 'vote.txt'
        if not ballot.exists():
            waiting += 1
            continue
        choice = ballot.read_text().strip()
        votes.setdefault(data['key'], []).append((data['mapping'].get(choice, choice), data['runs']))
    print(f'已评 {len(votes)} 道不同题面，待评 {waiting} 组，中断或失败 {unfinished} 组。')
    if not votes:
        return
    wins = {k: 0 for k in LABEL}
    times = {name: [] for name in ('single', 'duo')}
    for pairs in votes.values():
        for choice, _ in pairs:
            wins[choice] += 1 / len(pairs)
        for name in times:
            times[name].append(median(runs[name]['seconds'] for _, runs in pairs))
    print('按完整题面去重，每题等权。重复测评取各选项占比和耗时中位数。')
    for name, value in wins.items():
        print(LABEL[name], f'{value/len(votes):.1%}')
    for name, values in times.items():
        print(LABEL[name], f'耗时中位数 {median(values):.1f} 秒')


def main():
    p = argparse.ArgumentParser(description='用自己的完整题面盲评两份答复，仅 --run 调用模型并消耗额度。')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--run', type=Path, metavar='题面.txt', help='题面原文提交给双方，只读讨论')
    mode.add_argument('--vote', nargs=2, metavar=('编号', 'A/B/tie/neither'), help='投票后揭晓，各组限一次')
    mode.add_argument('--summary', action='store_true', help='离线查看已投票结果')
    args = p.parse_args()
    os.umask(0o077)
    try:
        if args.run:
            run(args.run.read_bytes().decode('utf-8'))
        else:
            if args.vote:
                vote(*args.vote)
            summary()
    except FileExistsError:
        p.error('该组已经投过票。')
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
