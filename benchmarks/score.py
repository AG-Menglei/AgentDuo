"""Closed-form oracle. Candidate answers are data and are never executed."""
import json
import re

BUGS = {
    'late': '到期当秒仍去重',
    'early': '提前一秒过期',
    'bucket': '使用固定时间桶',
    'refresh': '拒绝也刷新时间',
    'recent': '拒绝改变淘汰顺序',
    'tenant': '忽略租户',
    'item': '忽略事件 ID',
    'fold_id': 'ID 大小写混淆',
    'fold_tenant': '租户大小写混淆',
    'separate': '每个租户分别计算容量',
    'last': '满时删除最新项',
    'tie': '同秒按键名而非输入顺序淘汰',
    'full': '满时先淘汰再判断重复',
    'extra': '容量多留一项',
}


def simulate(case, bug=None):
    ttl, cap = case['ttl'], case['cap'] + (bug == 'extra')
    cache, output = {}, []
    for t, tenant, item in case['events']:
        key = ('' if bug == 'tenant' else tenant.lower() if bug == 'fold_tenant' else tenant,
               '' if bug == 'item' else item.lower() if bug == 'fold_id' else item)
        for k, start in list(cache.items()):
            expired = t - start >= ttl + (bug == 'late') - (bug == 'early')
            if bug == 'bucket':
                expired = t // ttl != start // ttl
            if expired:
                del cache[k]
        pool = [k for k in cache if bug != 'separate' or k[0] == tenant]
        if bug == 'full' and len(pool) >= cap:
            del cache[pool[0]]
        if key in cache:
            output.append('0')
            if bug == 'refresh':
                cache[key] = t
            if bug == 'recent':
                cache[key] = cache.pop(key)
            continue
        if bug != 'full' and len(pool) >= cap:
            victim = pool[-1] if bug == 'last' else pool[0]
            if bug == 'tie':
                victim = min(pool, key=lambda k: (cache[k], k))
            del cache[victim]
        cache[key] = t
        output.append('1')
    return ''.join(output)


def valid(case):
    def integer(x, lo, hi):
        return type(x) is int and lo <= x <= hi
    if not isinstance(case, dict) or set(case) != {'ttl','cap','events','expect'}:
        return False
    if not integer(case['ttl'], 1, 10) or not integer(case['cap'], 1, 3):
        return False
    events = case['events']
    if not isinstance(events, list) or not 1 <= len(events) <= 7:
        return False
    previous = 0
    for event in events:
        if not isinstance(event, list) or len(event) != 3 or not integer(event[0], previous, 30):
            return False
        if not all(isinstance(x, str) and re.fullmatch('[a-zA-Z]{1,3}', x) for x in event[1:]):
            return False
        previous = event[0]
    return isinstance(case['expect'], str) and re.fullmatch('[01]+', case['expect']) is not None and len(case['expect']) == len(events)


def extract(answer):
    arrays = []
    decoder = json.JSONDecoder()
    pos = 0
    while True:
        start = answer.find('[', pos)
        if start < 0:
            break
        try:
            obj, pos = decoder.raw_decode(answer, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        if isinstance(obj, list) and any(isinstance(x, dict) for x in obj):
            arrays.append(obj)
    if len(arrays) == 1 and len(arrays[0]) == 5:
        return arrays[0]
    return []


def score(answer):
    cases = extract(answer)
    hits, errors = {}, []
    if not cases:
        errors.append('没有找到唯一的五项测试数组')
    for i, case in enumerate(cases, 1):
        if not valid(case):
            errors.append(f'用例 {i} 不符合字段或输入约束')
            continue
        expected = simulate(case)
        if case['expect'] != expected:
            errors.append(f"用例 {i} 的期望值为 {case['expect']}，正确值为 {expected}")
            continue
        for bug in BUGS:
            if simulate(case, bug) != expected:
                hits.setdefault(bug, []).append(i)
    return dict(usable=not errors, correct=len(cases)-len(errors) if cases else 0, errors=errors,
                detected=len(hits), hits=hits, missed=[b for b in BUGS if b not in hits])
