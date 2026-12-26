"""Offline handoff via a linked skill and the real AgentDuo CLI with fake model replies."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "duo-handoff"

def ev(kind,**kw):
    return dict(type='event_msg',payload=dict(type=kind,**kw))

def msg(turn,user,text,extra=()):
    item=dict(type='UserMessage' if user else 'AgentMessage',id=str(uuid4()),content=[dict(type='text' if user else 'Text',text=text),*extra])
    return ev('item_completed',turn_id=turn,item=item)

class Handoff(unittest.TestCase):

    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name).resolve()
        self.dir=self.home/'work project'/ '空格'
        self.dir.mkdir(parents=True)
        self.extra = self.home / "fixtures"
        self.extra.mkdir()
        exe = self.home / 'source checkout' / 'duo'
        exe.parent.mkdir(parents=True)
        (exe.parent / "src").symlink_to(ROOT / "src", target_is_directory=True)
        skill = exe.parent / "skills" / SKILL.name
        shutil.copytree(SKILL, skill)
        link = self.home / ".codex/skills" / skill.name
        link.parent.mkdir(parents=True)
        link.symlink_to(skill, target_is_directory=True)
        self.script = link / "scripts/handoff.py"
        exe.write_text("""#!/usr/bin/python3 -IB
import sys,os
from pathlib import Path
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).parent / 'src'))
import room,duo
assert os.environ.get('AGENTDUO_HANDOFF_ACTIVE')=='1'
assert room.HOME.is_relative_to(Path.home())
def fake(who,sid,edit,prompt,folder,stop,**kwargs):
    if who=='agy' and os.environ.get('TEST_FAIL'):raise RuntimeError('mock unavailable')
    return sid or str(uuid4()),'PASS' if '独立验收' in prompt.splitlines()[0] else who+'-ok'
room.invoke=fake
duo.cli()
""")
        exe.chmod(0o700)
        self.tid=str(uuid4())
        self.env=dict(HOME=str(self.home),PATH='/usr/bin:/bin',CODEX_THREAD_ID=self.tid)
        self.f=self.home/'.codex/sessions/2026/12/24'/('rollout-abc-'+self.tid+'.jsonl')
        self.f.parent.mkdir(parents=True)
        self.tasks=self.home/'Library/Application Support/AgentDuo/tasks'
        self.meta=dict(type='session_meta',payload=dict(id=self.tid,cwd=str(self.dir),base_instructions='NEVER_PRIVATE'))
        update=msg('a',False,'正在做 ☀️')
        update['payload']['item']['phase']='commentary'
        self.rows=[self.meta,ev('task_started',turn_id='a'),
            msg('a',True,'我的需求\n《原文》\n$HOME $(exit 999)',[dict(type='local_image',path='/img.png')]),
            update,update,
            dict(type='response_item',payload=dict(type='message',role='user',content=[dict(type='input_text',text='NEVER_SYSTEM')])),
            ev('item_completed',item=dict(type='Reasoning',text='NEVER_REASONING')),
            ev('item_completed',item=dict(type='CommandExecution',text='NEVER_PRIVATE_PATH')),
            msg('a',False,'完成了一半\n\nx=2'),
            dict(type='compacted',payload=dict(message='NEVER_COMPACTED')),
            ev('task_started',turn_id='b'),msg('b',True,'$duo-handoff 继续'),
            msg('b',False,'NEVER_AFTER_REQUEST')]
        self.write()

    def write(self):
        self.f.write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in self.rows))

    def call(self,*args,rc=0):
        r=subprocess.run(['/usr/bin/python3','-I','-B',str(self.script),*args],cwd=self.dir,env=self.env,input='接着实现解析器。'.encode(),capture_output=True,timeout=20)
        self.assertEqual(r.returncode,rc,(r.stdout+r.stderr).decode()[:600])
        self.assertNotIn('我的需求',r.stdout.decode())
        return (r.stdout+r.stderr).decode()

    def preview(self):
        return json.loads(self.call())

    def send(self,key,*args,rc=0):
        return self.call('--send',key,'--title','开发解析器',*args,rc=rc)

    def state(self):
        path,=self.tasks.glob('*/state.json')
        return json.loads(path.read_bytes())

    def test_serial(self):
        p=self.preview()
        self.assertEqual((p['users'],p['replies'],p['image_refs']),(2,2,1))
        self.assertFalse(self.tasks.exists())
        self.rows.append(msg('b',False,'NEVER_SELF'))
        self.write()
        args=['--mode','edit','--folder',str(self.dir),'--folder',str(self.extra)]
        self.send(p['snapshot'],*args)
        state=self.state()
        self.assertEqual((state['status'],state['schedule'],state['mode'],state['participants']),('done','serial','edit',['codex','agy']))
        self.assertEqual(len(state['exchanges']),8)
        self.assertEqual(state['folders'],[str(self.dir),str(self.extra)])
        self.assertNotIn('NEVER',str(state))
        for x,party in zip(state['exchanges'],('codex','agy')):
            self.assertEqual(x['who'],party)
            for phrase in ['接着实现解析器。','我的需求\n《原文》\n$HOME $(exit 999)','正在做 ☀️','完成了一半\n\nx=2','$duo-handoff 继续','/img.png']:
                self.assertEqual(x['prompt'].count(phrase),1)
        self.assertIn('未重复派发',self.send(p['snapshot'],*args))
        self.assertEqual(self.state()['id'],state['id'])

    def test_stale(self):
        key=self.preview()['snapshot']
        self.rows.append(msg('b',True,'不发了'))
        self.write()
        self.send(key,rc=1)
        self.assertFalse(self.tasks.exists())

    def test_guard(self):
        del self.env['CODEX_THREAD_ID']
        self.call(rc=1)
        self.env.update(CODEX_THREAD_ID=self.tid,AGENTDUO_HANDOFF_ACTIVE='1')
        self.call(rc=1)
        del self.env['AGENTDUO_HANDOFF_ACTIVE']
        self.meta['payload']['id']=str(uuid4())
        self.write()
        self.call(rc=1)
        self.meta['payload']['id']=self.tid
        self.rows.append(ev('task_started',turn_id='c'))
        self.write()
        self.call(rc=1)
        self.rows.append(msg('c',True,'AgentDuo '+str(uuid4())+' · 交付'))
        self.write()
        self.call(rc=1)
        self.assertFalse(self.tasks.exists())

    def test_rollback(self):
        self.rows.extend([ev('thread_rolled_back',num_turns=1),ev('task_started',turn_id='d'),msg('d',True,'新目标')])
        self.write()
        self.send(self.preview()['snapshot'],'--lead','agy','--schedule','parallel')
        state=self.state()
        self.assertNotIn('$duo-handoff 继续',str(state))
        self.assertIn('新目标',str(state))
        self.assertEqual((state['chair'],state['mode'],state['schedule']),('agy','discuss','parallel'))

    def test_old(self):
        self.rows=[self.meta,ev('user_message',message='a'), ev('agent_message',message='b'), ev('user_message',message='c')]
        self.write()
        self.assertEqual(self.preview()['users'],2)

    def test_invalid(self):
        with self.f.open('ab') as w:w.write(b'{')
        self.call(rc=1)
        self.write()
        self.f.with_name('rollout-other-'+self.tid+'.jsonl').write_bytes(self.f.read_bytes())
        self.call(rc=1)

    def test_failed(self):
        self.env['TEST_FAIL']='1'
        r=self.send(self.preview()['snapshot'],rc=1)
        self.assertIn('"status": "failed"',r)
        self.assertIn('mock unavailable',r)
        self.assertEqual(len(list(self.tasks.glob('*'))),1)

    def test_oversize(self):
        self.rows.append(msg('b',True,'z'*(8*1024*1024)))
        self.write()
        self.assertIn('8 MiB',self.call(rc=1))
        self.assertFalse(self.tasks.exists())
if __name__=='__main__':unittest.main(verbosity=2)
