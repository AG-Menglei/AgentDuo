"""Offline cross-checks for the benchmark. Uses no CLI and no network."""
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import BUGS, score, simulate
from report import stale_position


def reference(case):
    """Independent FIFO implementation using expiry deadlines."""
    queue, result = [], ''
    for t, tenant, item in case['events']:
        queue = [(end, k) for end, k in queue if end > t]
        key = tenant, item
        if any(k == key for _, k in queue):
            result += '0'
        else:
            result += '1'
            queue.append((t+case['ttl'], key))
            queue = queue[-case['cap']:]
    return result


class ScoreTests(unittest.TestCase):
    def test_reference_and_reachability(self):
        rng = random.Random(1221)
        found = set()
        for _ in range(5000):
            events = [[t, rng.choice('AaB'), rng.choice('XxY')]
                      for t in sorted(rng.choices(range(8),k=rng.randint(1,7)))]
            case = dict(ttl=rng.randint(1,10),cap=rng.randint(1,3),events=events)
            expected = reference(case)
            self.assertEqual(simulate(case), expected)
            found.update(b for b in BUGS if b not in found and simulate(case,b) != expected)
        self.assertEqual(found, set(BUGS))

    def test_expiry_same_timestamp_and_case(self):
        case = dict(ttl=2,cap=2,events=[[0,'A','x'],[0,'A','X'],[1,'A','x'],
                                         [1,'B','x'],[1,'A','x'],[3,'A','x']])
        self.assertEqual(simulate(case), '110111')

    def test_exploratory_reentry_probe(self):
        case = dict(ttl=3, cap=2, events=[[0,'A','x'],[1,'A','y'],[3,'A','x'],
                                          [3,'A','z'],[3,'A','x']])
        self.assertEqual(reference(case), '11110')
        self.assertEqual(stale_position(case), '11111')
        case['events'][2][0] = 2
        self.assertEqual(stale_position(case), reference(case))

    def test_wrong_expectations_and_duplicates(self):
        case = dict(ttl=2,cap=1,events=[[0,'A','x'],[2,'A','x']],expect='10')
        bad = score(json.dumps([case]*5))
        self.assertFalse(bad['usable'])
        self.assertEqual(bad['detected'],0)
        case['expect'] = '11'
        good = score("说明\n"+json.dumps([case]*5)+"\n")
        self.assertTrue(good['usable'])
        self.assertEqual(good['hits'],{'late':[1,2,3,4,5]})
        self.assertEqual(good['detected'],1)

    def test_format_and_limit(self):
        case = dict(ttl=2,cap=1,events=[[0,'A','x']],expect='1')
        for s in ('', '[]', json.dumps([case]*6), json.dumps([case]*5)*2,
                  json.dumps([dict(case,cap=True)]*5)):
            self.assertFalse(score(s)['usable'])


if __name__ == '__main__':
    unittest.main()
