"""Offline public Antigravity streams, local activity and history isolation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import Future
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from activity import safe_text
import agents
import duo
from live import AntigravityStream, NativeEvents, Preview
import room


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.preview = Preview()
        self.preview.begin({'agy': {'stage':'直接回答', 'time':1}})
        self.update = lambda *args: self.preview.update("agy", *args)
        self.native = NativeEvents('agy', self.update, self.preview.step)

    def steps(self):
        return self.preview.snapshot()['rows'][0]['steps']

    def step(self, index, state, kind="tool", **details):
        self.native.feed(dict(event="step_update", step_update=dict(step_type=kind, step_index=index,
                                                                   state=state, **details)))

    def test_stream_order_and_results(self):
        self.step(0,'ACTIVE','thinking',text_delta='never disclose')
        self.step(0,'DONE','thinking',text_delta='never disclose')
        self.step(1,'ACTIVE','agent_response',text_delta='我先看文件')
        self.step(2,'ACTIVE',tool_name='view_file',tool_info=dict(parameters=dict(AbsolutePath="a.txt")))
        before = self.preview.snapshot()
        self.step(3,'ACTIVE',tool_name='run_command')
        self.step(3,'DONE',duration_seconds=.15,tool_info=dict(error={'message':'no such file'}))
        self.step(2,'DONE',tool_info=dict(output='ok'))
        self.step(2,'DONE',tool_info=dict(output='ok'))
        rows = self.steps()
        self.assertEqual([s['kind'] for s in rows], ['analysis','note','tool','tool'])
        self.assertNotIn('never disclose', str(rows))
        self.assertEqual(rows[1]['output'], '我先看文件')
        self.assertEqual(before['rows'][0]['steps'][-1]['state'], 'running')
        self.assertEqual(rows[2]['target'], 'a.txt')
        self.assertEqual(rows[2]['output'], 'ok')
        self.assertEqual(rows[3]['state'], 'failed')
        self.assertEqual(rows[3]['seconds'], .15)
        self.assertIn('no such file', rows[3]['error'])
        version = self.preview.snapshot()['revision']
        self.step(4,'ACTIVE','agent_response',text_delta='临时最终文字')
        self.assertNotIn('steps',self.preview.snapshot(version)['rows'][0])
        self.assertNotIn('临时最终文字',str(self.preview.finish('agy')))
        self.assertEqual(self.preview.snapshot()['rows'], [])

    def test_acp_updates_and_session_scope(self):
        sid = str(uuid4())
        reader = AntigravityStream(sid,'',Path('/tmp'),'',self.update,None,activity=self.preview.step)
        def send(event, session=sid, **body):
            reader.feed(dict(method='session/update',params=dict(sessionId=session,
                              update=dict(sessionUpdate=event,**body))))
        send('tool_call',toolCallId='before')
        reader.waiting=5
        send('tool_call',session='other',toolCallId='wrong')
        self.assertEqual(self.steps(),[])
        for _ in range(4):
            send('agent_thought_chunk',content=dict(type='text',text='never disclose'))
        send('tool_call',toolCallId='A',kind='edit',status='pending',title='修改文件',
             rawInput='{"TargetFile":"a.py"}',locations=[dict(path='a.py',line=3)])
        send('tool_call',toolCallId='B',kind='read',title='看代码')
        send('tool_call_update',toolCallId='B',status='completed',
             content=[dict(type='content',content=dict(type='text',text='Hello <html>'))])
        send('tool_call_update',toolCallId='A',status='completed',rawOutput={'ok':True},
             content=[dict(type='diff',oldText='old',newText='new',path='a.py')])
        rows = self.steps()
        self.assertEqual(len(rows),3)
        self.assertNotIn('never disclose',str(rows))
        self.assertEqual(rows[1]['name'],'edit')
        self.assertEqual(rows[1]['target'],'a.py')
        self.assertIn('new',rows[1]['content'])
        self.assertIn('ok',rows[1]['output'])
        self.assertEqual(rows[2]['content'],'Hello <html>')
        self.assertEqual(rows[2]['state'],'done')

    def test_permission_is_not_success(self):
        sid = str(uuid4())
        f = Future()
        reader = AntigravityStream(sid,'',Path('/tmp'),'',self.update,lambda *args:f,activity=self.preview.step)
        reader.waiting = 5
        reader.feed(dict(id=4,method='session/request_permission',params=dict(sessionId=sid,
                    toolCall=dict(toolCallId='cmd',kind='execute',rawInput=dict(CommandLine='pwd')),
                    options=[dict(kind=k,optionId=k) for k in ('allow_once','reject_once')])))
        self.assertEqual(self.steps()[0]['state'],'pending')
        f.set_result(False)
        self.assertIn(b'reject_once', next(reader.answers()))
        self.assertEqual(self.steps()[0]['state'],'denied')
        reader.feed(dict(method='session/update',params=dict(sessionId=sid,
                    update=dict(sessionUpdate='tool_call_update',toolCallId='cmd',status='completed'))))
        self.assertEqual(self.steps()[0]['state'],'denied')

    def test_bounded_details_and_masking(self):
        self.step(0,'ACTIVE',tool_name='read_file',
                  tool_info=dict(parameters={'AbsolutePath':'/test/.env.local'}))
        self.step(0,'DONE',tool_info=dict(output='do-not-print'))
        self.step(1,'DONE',tool_name='run_command',tool_info=dict(
            parameters={'apiKey':'do-not-print','CommandLine':'curl --token do-not-print'},
            output='Authorization: Bearer do-not-print\n'+'a'*40000))
        self.assertNotIn('do-not-print',str(self.steps()))
        self.assertLess(len(self.steps()[1]['output']), 8400)
        self.assertIn('已截断',self.steps()[1]['output'])
        self.assertNotIn('do-not-print',safe_text("-----BEGIN PRIVATE KEY-----\ndo-not-print"))
        self.assertNotIn('do-not-print',safe_text("https://do-not-print@host"))
        self.assertNotIn('\u202e',safe_text('visible\u202eend'))

    def test_desktop_stream_pipeline_preserves_burst(self):
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(room, HOME=Path(tmp),BASE=Path(tmp)/'tasks'):
            cli=Path(tmp)/'mock-agy'
            cli.write_text('#!'+sys.executable+'\n'+"""
import json, sys
sys.stdin.readline()
for i in range(80):
    entry=dict(step_type="tool", state="DONE", tool_name="view_file",step_index=i,
               tool_info={"parameters":{"AbsolutePath":str(i)+".txt"},"output":"contents-"+str(i)})
    print(json.dumps(dict(event="step_update",step_update=entry)))
print(json.dumps(dict(event="result",result=dict(status="SUCCESS",
      conversation_id="b4ad646d-743f-45eb-9b52-3946830ad21b",response="done"))))
""")
            cli.chmod(0o700)
            with patch.object(agents, 'executable', return_value=str(cli)):
                job=room.make_job('测试',chair='agy',participants=['agy'])
                room.Discussion(job,live=Preview()).run()
                self.assertEqual(job['status'],'done',job['detail'])
                reopened=duo.get_state(job['id'])
                rows=reopened['activities'][reopened['messages'][-1]['activityId']]
                self.assertEqual([r['target'] for r in rows],[str(i)+'.txt' for i in range(80)])
                self.assertEqual(rows[-1]['output'],'contents-79')

    def test_interrupted_and_new_stage(self):
        self.step(2,'ACTIVE',tool_name='read_file')
        key,steps=self.preview.finish('agy')
        self.assertEqual(steps[0]['state'],'unfinished')
        self.preview.begin({'agy':{'stage':'验收','time':2}})
        row=self.preview.snapshot()['rows'][0]
        self.assertNotEqual(row['activityId'],key)
        self.assertEqual(row['steps'],[])

    def test_reopen_success_failure_and_followup(self):
        def reply(key,session,edit,prompt,folder,stop,activity,progress,**kwargs):
            self.assertNotIn('tool-output-only',prompt)
            reader = NativeEvents(key,progress,activity)
            reader.feed({'event':'step_update','step_update':dict(step_type='tool',state='DONE',
                tool_name='view_file',step_index=1,tool_info=dict(output='tool-output-only'))})
            if session:
                raise ValueError("test interruption")
            return str(uuid4()), "全部完成"
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(room,HOME=Path(tmp),
                 BASE=Path(tmp)/'tasks',invoke=reply):
            job=room.make_job('测试',chair='agy',participants=['agy'])
            room.Discussion(job,live=Preview()).run()
            uid=job['id']
            self.assertEqual(job['status'],'done',job['detail'])
            for filename in ('state.json','conversation.md','summary.json'):
                self.assertNotIn('tool-output-only',(room.directory(uid)/filename).read_text())
            for raw in (False,True):
                view=duo.get_state(uid,raw)
                rec=view['exchanges' if raw else 'messages'][-1]
                self.assertEqual(view['activities'][rec['activityId']][0]['output'],'tool-output-only')
            next_job=room.make_job('继续',chair='agy',uid=uid)
            room.Discussion(next_job,live=Preview()).run()
            self.assertEqual(next_job['status'],'failed')
            after=duo.get_state(uid)
            self.assertTrue(after['messages'][-1]['activityOnly'])
            self.assertEqual(len(after['activities']),2)
            self.assertNotIn('activityOnly',str(room.load(uid)))
            self.assertNotIn('tool-output-only',room.manuscript(next_job))


if __name__ == '__main__':
    unittest.main()
