"""Exercise blind voting without invoking either provider."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import blind


class BlindTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = io.StringIO()
        for ctx in (patch.object(blind, 'BASE', Path(tmp.name)), redirect_stdout(self.output),
                    patch.object(blind, 'duo', lambda task: dict(answer='第二份', calls={'codex':3,'agy':4})),
                    patch.object(blind, 'single', lambda task: dict(answer='第一份', calls={'codex':1}))):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def test_blind_and_reveal(self):
        path = blind.run('题面')
        body = (path / 'AB.txt').read_text()
        self.assertIn('第一份', body)
        self.assertIn('第二份', body)
        self.assertNotIn('Codex', body)
        self.assertNotIn('Duo', body)
        mapping = json.loads((path / '.record.json').read_bytes())['mapping']
        choose = next(k for k in mapping if mapping[k] == 'duo')
        self.assertIn('【答复 ' + choose + '】\n\n第二份', body)
        blind.vote(path.name, choose)
        with self.assertRaises(FileExistsError):
            blind.vote(path.name, 'neither')
        blind.summary()
        self.assertIn('Duo 100.0%', self.output.getvalue())

    def test_weight_repeats_and_skip_pending(self):
        for task, choice in [('题一','tie'), ('题一','neither'), ('题二','tie')]:
            blind.vote(blind.run(task).name, choice)
        blind.run('题三')
        blind.summary()
        self.assertIn('同样好 75.0%', self.output.getvalue())
        self.assertIn('都不合格 25.0%', self.output.getvalue())
        self.assertIn('待评 1 组', self.output.getvalue())

    def test_failures_are_not_votes(self):
        with patch.object(blind, 'single', return_value={'error':'超时'}):
            with self.assertRaisesRegex(ValueError, '超时'):
                blind.run('题一')
        with self.assertRaises(ValueError):
            blind.run(' ')
        blind.summary()
        self.assertIn('中断或失败 1 组', self.output.getvalue())


if __name__ == '__main__':
    unittest.main()
