"""Render paired results locally. Never ask a model to judge another model."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import UUID

from score import BUGS, extract, score, simulate, valid


def stale_position(case):
    """Exploratory fault from the discussion, deliberately outside the fixed scorer."""
    cache = {}
    result = ''
    for t, tenant, item in case['events']:
        key = tenant, item
        # A returning expired key incorrectly keeps its old FIFO position.
        cache = {k: end for k, end in cache.items() if k == key or t < end}
        if key in cache and t < cache[key]:
            result += '0'
            continue
        if key not in cache and len(cache) == case['cap']:
            del cache[next(iter(cache))]
        cache[key] = t + case['ttl']
        result += '1'
    return result


def reentry_hits(text):
    hits = []
    for i, case in enumerate(extract(text), 1):
        if valid(case) and case['expect'] == simulate(case):
            faulty = stale_position(case)
            if faulty != case['expect']:
                hits.append(f"第 {i} 例（{case['expect']} → {faulty}）")
    return '、'.join(hits) or '未检出'


def stages(data):
    """Use the matching local transcript when available. Do not grade drafts as finals."""
    duo = data['runs']['duo']
    uid = str(UUID(duo['taskId']))
    folder = Path.home() / 'Library/Application Support/AgentDuo/tasks' / uid
    try:
        log = json.loads((folder / 'state.json').read_bytes())
    except (OSError, ValueError):
        return []
    count = sum(duo['calls'].values())
    steps = log['exchanges'][:count]
    messages = log['messages'][1:count+1]
    if (log['messages'][0]['text'] != data['prompt'] or len(messages) != count or
            len(steps) != count or messages[-2]['text'] != duo['answer']):
        return []
    names = {'codex':'Codex', 'agy':'Antigravity'}
    lines = ['', '## 协作过程观察', '',
             '下表只对包含完整五项数组的提案和交付做附加检查。独立提案没有被要求交付完整答案，过程得分不参与最终比较。','',
             '| 阶段 | 参与者 | 约耗时（秒） | 正确用例 | 命中缺陷 |','|---|---|---:|---:|---:|']
    for step, msg in zip(steps, messages):
        stage = msg['stage']
        content = msg['text']
        correct, hits = '—', '—'
        if stage in ('独立提案', '综合交付', '修订交付') and extract(content):
            result = score(content)
            correct = str(result['correct'])
            hits = str(result['detected'])
        lines.append(f"| {stage} | {names[msg['who']]} | {msg['time']-step['time']:.1f} | {correct} | {hits} |")
    if any(m['stage'] == '交叉质疑' and m['who'] == 'agy'
           and '过期重入只原地改时间未移队尾' in m['text'] for m in messages):
        lines += ['', '### 事后核查一条交叉质疑', '',
                  'Antigravity 提到一个预设清单外的错误。过期的键再次到达时，如果只修改时间却保留原来的排队位置，后续满容量淘汰时可能删错键。',
                  '用 [额外的错误实现](../../report.py) 同时检查各份答案。下表从正确输出指向错误实现的实际输出。此项源于本次讨论，单独展示，不加入原始分数。','',
                  '| 阶段 | 能检出该错误的有效用例 |', '|---|---|',
                  '| 单 Codex 最终答复 | '+reentry_hits(data['runs']['single']['answer'])+' |']
        for m in messages:
            if m['stage'] in ('独立提案','回应质疑','综合交付','修订交付') and extract(m['text']):
                lines.append(f"| Duo 中的 {names[m['who']]} · {m['stage']} | {reentry_hits(m['text'])} |")
    return lines


def make_report(path):
    data = json.loads(path.read_bytes())
    if sha256(Path(__file__).with_name('score.py').read_bytes()).hexdigest() != data['scorer_sha256']:
        raise ValueError('评分器已修改，请先检查版本。')
    if (sha256(data['prompt'].encode()).hexdigest() != data['prompt_sha256'] or
            Path(__file__).with_name('task.txt').read_bytes() != data['prompt'].encode()):
        raise ValueError('题面与记录不符。')
    runs = data['runs']
    if len(runs) != 2 or any('error' in r for r in runs.values()):
        raise ValueError('对照未完成，请查看 result.json，不能按质量判胜。')
    a, b = runs['single'], runs['duo']
    sa, sb = score(a['answer']), score(b['answer'])
    if {'single':sa,'duo':sb} != data['scores']:
        raise ValueError('离线复算与原始得分不符。')
    names = {'single':'单 Codex', 'duo':'Duo'}
    lines = ['# 一次缓存去重测试设计对照','',
             '本次共有 1 道题。先后顺序为'+'、'.join(names[k] for k in runs)+'。Duo 由 Codex 主持，Antigravity 复核。',
             '两个条件各自使用全新的只读会话。比较题目相同，Duo 还会增加协作指令。','',
             '| 指标 | 单 Codex | Duo |','|---|---:|---:|',
             f"| 期望值和格式正确的用例 | {sa['correct']}/5 | {sb['correct']}/5 |",
             f"| 有效用例发现的缺陷 | {sa['detected']}/{len(BUGS)} | {sb['detected']}/{len(BUGS)} |",
             f"| 总耗时（秒） | {a['seconds']:.2f} | {b['seconds']:.2f} |",
             f"| 模型交互轮数 | {sum(a['calls'].values())} | {sum(b['calls'].values())} |",'',
             '只有期望值通过独立检查的用例才计入覆盖。同一个缺陷被多条用例命中只算一次。'
             '耗时包含命令启动、网络等待、协作调度和修订。交互轮数无法直接换算为费用。','']
    if a['seconds']:
        lines += [f"Duo 用时约为单 Codex 的 {b['seconds']/a['seconds']:.2f} 倍。"]
    if b['firstDelivery'] != b['answer']:
        first = score(b['firstDelivery'])
        lines += [f"Duo 首次交付命中 {first['detected']} 种，修订后命中 {sb['detected']} 种。"]
    for key, stats in [('单 Codex',sa),('Duo',sb)]:
        for error in stats['errors']:
            lines.append(key+' · '+error)
    if set(sa['hits']) == set(sb['hits']):
        lines += ['两组有效用例发现的缺陷种类完全相同。']
    else:
        for name, x, y in [('单 Codex',sa,sb),('Duo',sb,sa)]:
            extra = [v for k, v in BUGS.items() if k in x['hits'] and k not in y['hits']]
            if extra:
                lines += [f"只有{name}发现了{'、'.join(extra)}。"]
    lines += stages(data)
    lines += ['','## 各缺陷被哪些测试用例发现','',
              '数字表示各自答案中从 1 开始的用例编号。破折号表示没有发现。','',
              '| 预设错误 | 单 Codex | Duo |','|---|---|---|']
    for k, label in BUGS.items():
        cells = ['、'.join(map(str,x['hits'].get(k,[]))) or '—' for x in (sa,sb)]
        lines.append('| '+' | '.join([label]+cells)+' |')
    lines += ['', '## 如何解读','',
              '这里只测一项能力，即能否设计出正确且能抓住缺陷的用例。14 种缺陷属于同一题，不能把它们当作 14 场独立胜负。'
              '本次没有控制总推理预算，也没有测量 token 或账单，无法据此推断长期胜率或成本。','',
              '## 复核材料','','[题面](../../task.txt) · [评分器](../../score.py) · [双方原始交付与逐项得分](result.json)','',
              'AgentDuo 任务 ID 为 `'+b['taskId']+'`。']
    return '\n'.join(lines)+'\n'


if __name__ == '__main__':
    path = Path(sys.argv[1])
    target = path.with_name('对照结果.md')
    target.write_text(make_report(path))
    print(target)
