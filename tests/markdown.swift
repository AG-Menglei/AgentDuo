// Offline WKWebView smoke test. The bridge records clicks without launching either CLI.
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let dark = ProcessInfo.processInfo.environment["DUO_TEST_DARK"] == "1"
app.appearance = NSAppearance(named:dark ? .darkAqua : .aqua)
let ui = URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("ui")

final class Preview: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    var view: WKWebView!
    var window: NSWindow!
    var copies = [String]()
    var files = [String]()
    var previews = [String]()
    var exports = [String]()
    var starts = [String]()
    var modes = [String]()
    var schedules = [String]()
    var reviews = [String]()
    var roots = [String]()
    let checks = [
        #"""
        window.assertMD=(v,key)=>{if(!v)throw new Error(key)};
        assertMD($('exportMD').hidden,'no export for an empty composer');
        $('phone').click();
        receive({type:'mobile',enabled:false});
        $('phoneSettings').querySelector('.confirm').click();
        receive({type:'mobile',enabled:false,starting:true});
        assertMD($('phoneSettings').innerText.includes('HTTPS'),'show certificate progress');
        const mobile={type:'mobile',enabled:true,url:'https://mac.example.ts.net:47631/',
          devices:[{id:'fixture',name:'Phone',online:true,ip:'100.64.0.3',allowed:false}],extra:[]};
        receive(mobile);
        assertMD(document.querySelector('.pair-url').textContent===mobile.url,'phone URL');
        document.querySelector('.phone-row button').click();
        mobile.devices[0].allowed=true;
        receive(mobile);
        assertMD($('phone').innerText.includes('已授权'),'phone indicator');
        document.querySelector('.phone-row button').click();
        $('close').click();
        receive({type:'mobile',enabled:false});
        assertMD($('cover').hidden,'phone status does not steal focus');
        window.codeText='def accept(now, start, ttl):\n    return now - start >= ttl\n';
        window.answer='## 缓存过期的边界条件\n\n当时间差 **恰好等于** `ttl` 时，键已过期。参考 [设计说明](https://example.com/docs) 和 [cache.py:18](src/cache.py:18)。\n\n| 场景 | 时间差 | 预期结果 |\n| :--- | ---: | :---: |\n| 到期前一秒 | 9 | 拒绝 |\n| 刚好到期 | 10 | 接纳 |\n\n```python\n'+codeText+'```\n\n> 过期判断应在容量检查之前完成。\n\n3. *第一项*\n   - 嵌套项目\n4. ~~删除项~~\n\n- [x] 已覆盖\n- [ ] 待验证\n\n---\n\n一个普通段落。';
        window.demo={id:'test',models:{},title:'缓存去重测试',folder:'/tmp/demo',status:'done',mode:'discuss',chair:'codex',updated:1,messages:[
          {who:'user',stage:'任务',text:'时间差恰好等于 `ttl` 的时候，缓存过期了吗？',time:1000},
          {who:'codex',stage:'直接回答',text:answer,time:1001}],
          exchanges:[{who:'codex',stage:'直接回答',prompt:'**prompt**',response:answer,time:1001}]};
        demo.models={codex:'gpt-6.3-astra',agy:'gemini-4-neon'};
        demo.efforts={codex:'xhigh',agy:'high'};
        receive({type:'state',started:true,task:demo,rows:[],active:null,defaults:{codex:{model:demo.models.codex,effort:'xhigh'},agy:{model:demo.models.agy,effort:'high'}}});
        receive({type:'health',agents:{codex:'ready',agy:'ready'}});
        receive({type:'models',key:'codex',options:[{id:demo.models.codex,name:'GPT-6.3-Astra',efforts:['xhigh','high']}]});
        receive({type:'models',key:'agy',options:[{id:demo.models.agy,name:'Gemini 4 Neon',efforts:['high','low'],requiresEffort:true}]});
        assertMD($('modelPanel').hidden&&$('modelToggle').getBoundingClientRect().top>=$('task').getBoundingClientRect().bottom,'compact footer');
        for(const node of [$('modelBrief'),$('context'),$('folder').querySelector('span')]){
          assertMD(node.clientWidth>0&&node.scrollWidth<=node.clientWidth+1,'full labels at medium width');
        }
        assertMD($('modelBrief').textContent.includes('极高')&&$('modelBrief').textContent.includes('Neon'),'model summary');
        $('stream').scrollTop=0;
        const root=document.querySelector('.markdown');
        assertMD(root&&root.querySelector('h2')&&root.querySelector('strong'),'heading / bold');
        assertMD(root.querySelector('td.md-right')&&root.querySelectorAll('tbody tr').length===2,'table');
        assertMD(root.querySelector('ol[start="3"] ul li')&&root.querySelector('blockquote')&&root.querySelector('s')&&root.querySelector('em')&&root.querySelector('hr'),'lists and quote');
        assertMD(root.querySelectorAll('.md-check').length===2&&root.querySelector('.checked'),'tasks');
        assertMD(root.querySelector('pre .hljs-keyword')&&root.querySelector('pre code').textContent===codeText,'code');
        assertMD(root.querySelector('a').href==='https://example.com/docs','web link');
        const chinese=document.createElement('div');
        renderMarkdown(chinese,'这是**“关键”**条件，且**建议（可选）**生效。','test');
        assertMD(chinese.querySelectorAll('strong').length===2&&!chinese.textContent.includes('**'),'Chinese punctuation');
        assertMD(document.querySelector('article .text').textContent===demo.messages[0].text,'question');
        root.querySelector('.md-file').click();root.querySelector('.md-copy').click();
        document.querySelectorAll('article .copy')[1].click();
        const refs=document.createElement('div');
        renderMarkdown(refs,'- [2026-12-18-plan.md](file:///tmp/strategy_review/2026-12-18-plan.md#L3-L27) 验收依据\n- [单行](file:///tmp/测试%20%231.md#L15)\n- [附件](file://localhost/tmp/a.md)','test');
        const links=refs.querySelectorAll('.md-file');
        assertMD(links.length===3&&!refs.textContent.includes('file:///')&&!refs.querySelector('a'),'local URLs hidden');
        assertMD(links[0].textContent==='2026-12-18-plan.md:3–27'&&links[1].textContent==='单行:15','line references');
        links.forEach(link=>link.click());
        const blocked=document.createElement('div');
        renderMarkdown(blocked,'[远程](file://server/share) [脚本](javascript:alert) [不安全](data:text/html,unsafe)','test');
        assertMD(!blocked.querySelector('a,button'),'unsafe file and script links');
        true
        """#,
        #"""
        document.querySelector('[data-tab=result]').click();
        assertMD(document.querySelectorAll('article').length===1&&document.querySelector('.markdown table'),'result');
        const hostile=document.createElement('div');
        renderMarkdown(hostile,'<img src="https://example.com/t" onerror="alert(1)">\n\n![图](https://example.com/a.png) [bad](javascript:foo) [bad](data:text/html,x)\n\n~~~html\n<script>alert("x")</script>\n~~~','test');
        assertMD(!hostile.querySelector('script,img,iframe,[onclick],[onerror],a:not([href^="https:"])')&&hostile.querySelector('pre').textContent.includes('<script>'),'untrusted HTML and URLs');
        const unclosed=document.createElement('div');
        renderMarkdown(unclosed,'```unknown\n    <tag>\n\n','test');
        assertMD(unclosed.querySelector('pre').textContent.startsWith('    <tag>'),'unclosed fence');
        document.querySelector('[data-tab=wire]').click();draw();
        assertMD(!document.querySelector('.markdown')&&document.querySelector('.text').textContent===answer,'raw exchange');
        const save=$('exportMD');
        assertMD(!save.hidden&&save.getBoundingClientRect().right<$('logs').getBoundingClientRect().left,'export fits');
        save.click();save.click();
        assertMD(save.disabled,'one save panel at a time');
        receive({type:'exportResult'});
        assertMD(!save.disabled,'cancel allows another export');
        save.click();receive({type:'exportResult',filename:'示例.md'});
        assertMD(!save.disabled&&$('toast').textContent.includes('示例.md'),'saved filename');
        $('toast').hidden=true;
        document.querySelector('[data-tab=result]').click();$('stream').scrollTop=0;
        receive({type:'filePreview',id:'test',path:'strategy_review/2026-12-18-plan.md',first:1,start:3,end:5,
                 lines:['# 计划','','第一项','第二项','第三项','','下一段']});
        assertMD(document.querySelectorAll('.source-lines .cited').length===3&&document.querySelector('.cited').dataset.line==='3','preview selection');
        document.querySelector('#info .secondary').click();
        true
        """#,
        #"""
        $('close').click();
        const height=$('stream').clientHeight;
        $('modelToggle').click();
        assertMD(!$('modelPanel').hidden&&height===$('stream').clientHeight,'overlay must not resize conversation');
        window.checkFit=()=>{
          const box=$('modelPanel').getBoundingClientRect();
          const send=$('send').getBoundingClientRect();
          assertMD(box.top>=0&&box.left>=0&&box.right<=innerWidth&&box.bottom<=send.top,'menu bounds');
          assertMD(send.right<=innerWidth&&send.bottom<=innerHeight&&send.width>=35,'send remains visible');
        };
        checkFit();
        document.querySelector('[data-member=codex]').click();
        assertMD($('schedule').hidden,'solo hides schedule');
        assertMD($('codexSettings').hidden&&$('modelMode').textContent==='仅 Antigravity','solo menu');
        $('agyEffort').value='low';$('agyEffort').dispatchEvent(new Event('change'));
        assertMD($('modelBrief').textContent.includes('Low'),'custom level');
        $('modelDone').click();
        assertMD($('modelPanel').hidden,'close menu');
        $('modelToggle').click();
        document.querySelector('[data-member=codex]').click();
        assertMD(!$('schedule').hidden,'duo schedule visible');
        $('agyEffort').value='high';$('agyEffort').dispatchEvent(new Event('change'));
        checkFit();
        for(const id of ['modelBrief','context']){
          assertMD($(id).scrollWidth<=$(id).clientWidth+1,id+' should fit at minimum window width');
        }
        assertMD($('modelToggle').title.includes('Gemini 4 Neon')&&$('context').title.includes('/tmp/demo'),'full tooltips');
        true
        """#,
        #"""
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
        assertMD($('modelPanel').hidden,'escape');
        $('new').click();$('modelToggle').click();checkFit();
        $('task').dispatchEvent(new Event('pointerdown',{bubbles:true}));
        assertMD($('modelPanel').hidden&&$('send').getBoundingClientRect().bottom<=innerHeight,'outside click');
        true
        """#,
        #"""
        const longText='[跳转到测试](#测试)\n\n'+answer+'\n\n## 测试\n\n'+answer;
        const messages=[
          {who:'codex',stage:'综合交付',model:demo.models.codex,effort:'xhigh',text:longText,time:1002},
          {who:'agy',stage:'独立验收',model:demo.models.agy,effort:'high',text:answer,time:1003}
        ];
        receive({type:'state',started:true,task:{...demo,messages},rows:[],active:null});
        const stream=$('stream'), streamTop=stream.getBoundingClientRect().top;
        const checkPinned=(i,who)=>{
          const line=stream.querySelectorAll('article .line')[i], rect=line.getBoundingClientRect();
          assertMD(Math.abs(rect.top-streamTop)<1&&line.querySelector('.avatar.'+who),'pinned speaker '+who);
          assertMD(rect.right<=innerWidth&&line.scrollWidth<=line.clientWidth,'speaker width');
          const copy=line.querySelector('.copy').getBoundingClientRect();
          assertMD(document.elementFromPoint(copy.x+10,copy.y+10).closest('.line')===line,'pinned copy hit target');
          return line;
        };
        stream.scrollTop=150;
        checkPinned(0,'codex');
        const [first,second]=stream.querySelectorAll('article');
        stream.scrollTop+=second.getBoundingClientRect().top-streamTop+120;
        assertMD(first.querySelector('.line').getBoundingClientRect().bottom<=streamTop,'previous speaker released');
        checkPinned(1,'agy').querySelector('.copy').click();
        stream.scrollTop=150;
        checkPinned(0,'codex');
        first.querySelector('.md-link').click();
        const heading=first.querySelectorAll('h2')[1].getBoundingClientRect();
        assertMD(heading.top>=checkPinned(0,'codex').getBoundingClientRect().bottom&&heading.bottom<streamTop+stream.clientHeight,'anchor clears speaker');
        document.querySelector('[data-tab=wire]').click();draw();
        stream.scrollTop=90;checkPinned(0,'codex');
        document.querySelector('[data-tab=result]').click();
        stream.scrollTop=150;checkPinned(0,'codex');
        true
        """#,
        #"""
        const promptText='分析一下今天的数据：\npaper-daily-20261217-230949.json';
        const followUp={who:'user',stage:'追问',time:1004,text:promptText};
        const bubbleDemo={...demo,title:'分析每日数据',messages:[
          followUp,
          {who:'codex',stage:'独立提案',model:demo.models.codex,effort:'xhigh',text:'我会先核对记录的时间范围和完整性，再按小时汇总数据。',time:1005},
          {...followUp,participants:['agy'],shareHistory:true,text:'只看下午的数据。'},
          {...followUp,text:'<b>原文</b>\n'+'a'.repeat(4000)}
        ]};
        receive({type:'state',started:true,task:bubbleDemo,rows:[],active:null});
        stream.scrollTop=0;
        const userRows=stream.querySelectorAll('.outgoing');
        assertMD(userRows.length===3&&!userRows[0].querySelector('.avatar'),'user rows only');
        const bubbles=Array.from(userRows,row=>row.querySelector('.text'));
        for(const bubble of bubbles){
          const box=bubble.getBoundingClientRect(), parent=bubble.closest('article').getBoundingClientRect();
          assertMD(Math.abs(box.right-parent.right)<1&&box.width<=parent.width*.8+1,'right aligned and bounded');
          assertMD(bubble.scrollWidth<=bubble.clientWidth+1&&!bubble.children.length,'wrap long filenames and preserve plain text');
        }
        assertMD(bubbles[0].textContent===promptText&&bubbles[0].clientHeight>bubbles[1].clientHeight&&bubbles[0].clientWidth>bubbles[1].clientWidth,'multiline and short bubble sizes');
        assertMD(userRows[1].querySelector('.recipient').textContent.includes('仅 Antigravity · 同步单聊'),'solo audience');
        const userCopy=userRows[0].querySelector('.copy');
        userCopy.focus();
        // A non-key WKWebView tracks the active element without matching :focus-within.
        assertMD(document.activeElement===userCopy,'copy can receive keyboard focus');
        if(document.hasFocus())assertMD(getComputedStyle(userCopy).opacity==='1','copy visible on focus');
        userCopy.click();userCopy.blur();
        assertMD(stream.querySelector('.line .avatar.codex').getBoundingClientRect().left<bubbles[0].getBoundingClientRect().left,'assistant remains left aligned');
        stream.scrollTop+=userRows[2].getBoundingClientRect().top-streamTop+120;
        assertMD(Math.abs(userRows[2].querySelector('.line').getBoundingClientRect().top-streamTop)<1,'long prompt tools stay pinned');
        assertMD(stream.scrollWidth<=stream.clientWidth,'no horizontal scroll');
        const previewTask={...bubbleDemo,messages:bubbleDemo.messages.slice(0,3)};
        receive({type:'state',started:true,task:previewTask,rows:[previewTask],active:null});
        stream.scrollTop=0;
        true
        """#,
        #"""
        const input=$('task'), enter=(params={},target=input)=>{
          const e=new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,...params});
          target.dispatchEvent(e);return e.defaultPrevented
        };
        input.value='请比较两组数据。\n保留时间范围。';input.dispatchEvent(new Event('input'));
        assertMD(!enter({shiftKey:true})&&!enter({isComposing:true}),'newline and IME defaults');
        input.dispatchEvent(new Event('compositionstart'));
        assertMD(!enter(),'composing Chinese');
        input.dispatchEvent(new Event('compositionend'));
        assertMD(!enter({},$('find'))&&!enter({},$('modelToggle')),'enter is scoped to task');
        assertMD(enter({repeat:true})&&!$('send').disabled,'ignore key repeat');
        assertMD(enter()&&$('send').disabled,'plain Enter sends once');
        enter();
        const nowLive=Date.now()/1000;
        const current={...demo,title:'比较两组数据',status:'running',updated:100,detail:'独立提案 · Codex 和 Antigravity 并行中',
          messages:[{...followUp,stage:'任务',text:input.value}],live:{revision:1,rows:[]}};
        receive({type:'state',started:true,task:current,active:current.id,rows:[current]});
        const frame={type:'live',id:current.id,version:100,revision:2,rows:[
          {who:'codex',stage:'独立提案',time:nowLive-8,status:'正在回复',text:'先对齐两组记录的**时间范围**，再比较同一时段内的变化。'},
          {who:'agy',stage:'独立提案',time:nowLive-8,status:'正在读取文件',text:'我会检查数据是否有缺失，并把重复记录单独列出。'}
        ]};
        receive(frame);
        assertMD(!$('live').hidden&&$('live').children.length===2&&$('live').querySelector('strong'),'dual preview');
        assertMD($('live').scrollWidth<=$('live').clientWidth,'minimum width preview');
        assertMD($('live').textContent.includes('重复记录')&&!$('messages').textContent.includes('重复记录'),'ephemeral');
        $('exportMD').click();receive({type:'exportResult',error:'保存失败'});
        assertMD(!$('exportMD').disabled&&$('toast').textContent==='保存失败','export failure feedback');
        $('toast').hidden=true;
        receive({...frame,id:'wrong',revision:9,rows:[]});
        receive({...frame,version:1,revision:9,rows:[]});
        receive({...frame,revision:1,rows:[]});
        assertMD($('live').children.length===2,'ignore delayed frames');
        true
        """#,
        #"""
        receive({...frame,revision:3,rows:[{...frame.rows[0],text:'生成中\n\n<img src=x>'}]});
        assertMD($('live').children.length===1&&!$('live').querySelector('img')&&$('live').textContent.includes('生成中'),'single preview');
        receive({type:'state',task:{...demo,updated:101},active:null,rows:[demo]});
        receive({...frame,revision:4});
        assertMD($('live').hidden&&!$('live').children.length&&document.querySelectorAll('#messages .markdown').length===1,'completed once');
        true
        """#,
        #"""
        window.stepsDemo=[
          {kind:'analysis',started:1000,state:'done'},
          {kind:'tool',started:1001,name:'view_file',target:'src/live.py',state:'done',input:'{"AbsolutePath":"src/live.py"}',output:'<img src=x onerror="window.injected=true">',seconds:0.14},
          {kind:'tool',started:1003,name:'execute',target:'python3 -B -m unittest discover -s tests',state:'running',input:'python3 -B -m unittest discover -s tests'}
        ];
        window.previewAgy={...frame.rows[1],activityId:'stage-1',steps:stepsDemo,text:'',status:'正在处理命令'};
        receive({type:'state',started:true,task:{...current,updated:110,live:{revision:1,rows:[frame.rows[0],previewAgy]}},active:current.id,rows:[]});
        window.logDemo=$('live').querySelector('.activity-log');
        assertMD(logDemo.open&&logDemo.querySelectorAll('.activity-step').length===3,'ordered timeline alongside Codex');
        window.expandedDemo=logDemo.querySelector('details');
        expandedDemo.querySelector('summary').click();
        assertMD(expandedDemo.open&&$('live').scrollWidth<=$('live').clientWidth+1,'expand tool');
        true
        """#,
        #"""
        assertMD(!window.injected&&!logDemo.querySelector('img')&&expandedDemo.textContent.includes('<img src=x')&&expandedDemo.textContent.includes('0.14 秒'),'plain tool output');
        const after=[stepsDemo[0],stepsDemo[1],{...stepsDemo[2],state:'failed',error:'exit 1'}, {kind:'tool',started:1004,state:'done',name:'search',target:'检查配置'}];
        const packetAgy={...frame,version:110,revision:2,rows:[{...previewAgy,steps:after}]};
        receive(packetAgy);
        assertMD(logDemo.isConnected&&expandedDemo.open&&logDemo.querySelectorAll('.activity-step').length===4,'retain open detail and new rows on completion of peer');
        const nextAgy={...previewAgy,text:'检查完成'};delete nextAgy.steps;
        receive({...packetAgy,revision:3,rows:[nextAgy]});
        assertMD(logDemo.querySelectorAll('.activity-step').length===4&&expandedDemo.open,'text-only frame preserves steps');
        const history={...demo,updated:111,activities:{'stage-1':after},messages:[demo.messages[0],{who:'agy',stage:'直接回答',text:'完成',time:1011,activityId:'stage-1'}]};
        receive({type:'state',task:history,active:null,rows:[history]});
        assertMD($('messages').contains(logDemo)&&expandedDemo.open&&logDemo.textContent.includes('失败'),'history keeps open details');
        logDemo.querySelectorAll('details')[1].querySelector('summary').click();
        true
        """#,
        #"""
        assertMD(logDemo.textContent.includes('exit 1')&&!logDemo.querySelector('img'),'see failed tool error');
        receive({type:'state',started:true,task:demo,active:null,rows:[demo]});
        assertMD(!document.querySelector('.activity-log'),'no log on older messages');
        true
        """#,
        #"""
        const project={...demo,folder:'/workspace/AgentDuo',folders:['/workspace/AgentDuo','/workspace/shared'],mode:'edit',updated:200,title:'检查跨目录变更'};
        const records=[project,{...project,id:'earlier',title:'设计测试',folders:[project.folder],knownFolders:[project.folder,'/workspace/tools']},
          {...demo,id:'other',folder:'/other/AgentDuo',title:'另一份项目'}, {...demo,id:'empty',folders:[],title:'随便聊聊'}];
        receive({type:'state',started:true,task:project,rows:records,active:null});
        assertMD(document.querySelectorAll('.project').length===3&&document.querySelectorAll('.project:first-child .row').length===2,'group tasks');
        document.querySelector('.project-toggle').click();
        assertMD(!document.querySelector('.project:first-child .row'),'collapse');
        $('find').value='设计';$('find').dispatchEvent(new Event('input'));
        assertMD(document.querySelectorAll('.row').length===1,'search collapsed project');
        $('find').value='';$('find').dispatchEvent(new Event('input'));document.querySelector('.project-toggle').click();
        $('folder').click();
        const boxes=()=>document.querySelectorAll('.folder-line input');
        assertMD(boxes().length===3&&boxes()[0].disabled&&boxes()[1].checked&&!boxes()[2].checked,'known roots');
        boxes()[1].click();boxes()[2].click();
        receive({type:'pickFolder',paths:['/workspace/common','/workspace/common','/workspace/docs']});
        assertMD(boxes().length===5&&chosenFolders().length===4,'add folders independently');
        true
        """#,
        #"""
        document.querySelector('.folder-actions .confirm').click();
        assertMD($('folder').innerText.includes('+3')&&$('send').getBoundingClientRect().right<innerWidth,'folder count and footer');
        $('task').value='运行离线测试';inputs();$('send').click();
        const approval={stage:'综合交付',who:'codex',token:'one',command:'python3 -m unittest discover -s tests',cwd:project.folder,reason:'验证本次修改'};
        const runningProject={...project,status:'running',updated:207,detail:'综合交付 · Codex',live:{revision:1,rows:[],approvals:[approval]}};
        receive({type:'state',started:true,task:runningProject,rows:records,active:project.id,awaiting:project.id});
        assertMD(!$('approval').hidden&&$('approval').innerText.includes(approval.command),'show request');
        true
        """#,
        #"""
        const allow=document.querySelector('#approval .confirm');
        allow.click();allow.click();
        receive({type:'live',id:project.id,version:207,revision:2,rows:[],approvals:[{...approval,who:'agy',token:'two',command:'<img src=x>'+'\npython3 test.py'.repeat(90)}]});
        assertMD(!$('approval').querySelector('img')&&document.querySelector('.review-details').scrollHeight>document.querySelector('.review-details').clientHeight,'scroll and escape');
        assertMD($('stop').getBoundingClientRect().bottom<=innerHeight&&document.querySelector('#approval .confirm').getBoundingClientRect().top>0,'stop and decision visible');
        document.querySelector('#approval .secondary').click();
        receive({type:'live',id:project.id,version:207,revision:3,rows:[],approvals:[]});
        assertMD($('approval').hidden,'clear request');
        assertMD($('schedule').parentElement===$('activity'),'active schedule');
        document.querySelector('[data-schedule=parallel]').click();
        assertMD(!task.schedule&&selectedSchedule()==='parallel','only change next schedule');
        $('mode').click();
        document.querySelector('[data-mode=discuss]').click();
        assertMD(task.mode==='edit'&&$('mode').textContent.includes('下轮 · 只读分析'),'running stays unchanged');
        receive({type:'state',task:project,rows:records,active:null});
        assertMD(selectedMode()==='discuss'&&$('mode').closest('footer'),'next mode survives completion');
        assertMD(selectedSchedule()==='parallel'&&$('schedule').parentElement===$('notes'),'next schedule retained');
        document.querySelector('.project-add').click();
        assertMD(chosenFolders().length===1&&chosenFolders()[0]===project.folder,'new task never auto grants extras');
        assertMD(selectedMode()==='full'&&$('mode').textContent.includes('完全访问'),'new full default');
        assertMD(selectedSchedule()==='review'&&$('schedule').getBoundingClientRect().bottom<innerHeight,'new review default');
        assertMD($('intro').textContent.includes('只读')&&$('calls').textContent.includes('4–6'),'review roles');
        $('modelToggle').click();
        window.assigned=k=>document.querySelector('[data-assign='+k+']');
        const member=k=>document.querySelector('[data-member='+k+']');
        assertMD(assigned('codex').textContent==='执行人'&&assigned('agy').textContent==='只读评审','default assignment');
        assigned('agy').click();
        assertMD(selectedRoles().executor==='agy'&&$('fullScope').textContent.includes('仅 Antigravity'),'swap executor');
        member('agy').click();member('codex').click();
        assertMD(participants().join()==='codex'&&member('codex').getAttribute('aria-pressed')==='true','preserve last selection');
        member('agy').click();
        assertMD(selectedRoles().executor==='codex'&&$('modelPanel').scrollWidth<=$('modelPanel').clientWidth+1,'restore collaboration');
        $('modelDone').click();
        assertMD(!$('notice').classList.contains('parallel-risk')&&$('fullScope').textContent.includes('仅 Codex'),'only Codex writes');
        $('task').value='部署测试环境';inputs();$('send').click();
        assertMD(!$('cover').hidden&&$('info').textContent.includes('Antigravity 只读')&&!$('info').textContent.includes('Codex 和 Antigravity'),'role consent');
        $('close').click();
        document.querySelector('[data-schedule=parallel]').click();
        assertMD($('notice').textContent.includes('串行')&&$('intro').textContent.includes('并行'),'parallel warning');
        $('mode').click();
        const accessRect=$('accessMenu').getBoundingClientRect();
        assertMD(accessRect.width>0&&accessRect.left>0&&accessRect.right<=innerWidth&&accessRect.top>0,'menu fits');
        true
        """#,
        #"""
        $('task').value='测试完全访问';inputs();$('send').click();
        assertMD(!$('cover').hidden&&$('info').textContent.includes('沙盒外')&&!submitting,'consent first');
        assertMD($('info').textContent.includes('Codex 和 Antigravity')&&$('info').textContent.includes('并行'),'names on full grant');
        document.querySelector('.access-actions .secondary').click();
        assertMD(!submitting&&$('task').value==='测试完全访问','cancel keeps draft');
        $('send').click();
        true
        """#,
        #"""
        document.querySelector('.access-actions .confirm').click();
        assertMD(submitting,'confirmed');
        const fullProject={...project,mode:'full',updated:300,schedule:'parallel',fullAccessAgents:['codex','agy']};
        receive({type:'state',started:true,task:fullProject,rows:records,active:null});
        assertMD(selectedSchedule()==='parallel','inherits last selection');
        document.querySelector('[data-schedule=serial]').click();
        $('task').value='继续';inputs();$('send').click();
        assertMD(submitting&&$('cover').hidden,'same chat carries consent');
        receive({type:'state',started:true,task:{...fullProject,schedule:'serial',updated:301},rows:records,active:null});
        $('mode').click();document.querySelector('[data-mode=discuss]').click();
        $('task').value='切回只读';inputs();$('send').click();
        receive({type:'state',started:true,task:{...project,mode:'discuss',updated:302},rows:records,active:null});
        $('mode').click();document.querySelector('[data-mode=full]').click();
        $('task').value='重新授权';inputs();$('send').click();
        assertMD(!$('cover').hidden&&!submitting,'regrant requires confirmation');
        $('close').click();$('mode').click();
        true
        """#,
        #"""
        toggleAccess(false);
        receive({type:'state',started:true,task:{...fullProject,fullAccessAgents:['codex']},rows:records,active:null});
        $('task').value='新增参与者';inputs();$('send').click();
        assertMD(!$('cover').hidden&&!submitting,'new full participant needs consent');
        $('close').click();
        assertMD($('schedule').getBoundingClientRect().right<innerWidth,'buttons fit');
        document.querySelector('[data-schedule=review]').click();
        $('task').value='部署到测试环境';inputs();$('send').click();
        assertMD(submitting&&$('cover').hidden,'Codex-only grant covers a read-only reviewer');
        const reviewed={...fullProject,updated:303,fullAccessAgents:['codex'],schedule:'review',executor:'codex',messages:[
          demo.messages[0],{who:'codex',stage:'执行交付',text:'部署验证结果',time:1020},
          {who:'agy',stage:'独立验收',text:'PASS',time:1021}]};
        receive({type:'state',started:true,task:reviewed,rows:records,active:null});
        document.querySelector('[data-tab=result]').click();
        assertMD($('messages').textContent.includes('部署验证结果')&&$('messages').textContent.includes('PASS'),'review delivery');
        $('modelToggle').click();assigned('agy').click();$('modelDone').click();
        $('task').value='切换执行人';inputs();$('send').click();
        assertMD(!$('cover').hidden&&$('info').textContent.includes('Codex 只读')&&!submitting,'new executor needs consent');$('close').click();
        document.querySelector('[data-schedule=serial]').click();
        $('task').value='切换执行方式';inputs();$('send').click();
        assertMD(!$('cover').hidden&&!submitting,'widening reviewer access requires consent');$('close').click();
        true
        """#,
        #"""
        const assertFits=()=> {
          assertMD($('send').getBoundingClientRect().bottom<=innerHeight,'visible composer');
          for(const node of [$('stream'),$('editor'),document.querySelector('header'),$('list')])
            assertMD(node.scrollWidth<=node.clientWidth+1,'horizontal overflow '+node.id);
        };
        receive({type:'state',task,rows:records,active:'other',awaiting:'other'});
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'s',ctrlKey:true,metaKey:true}));
        assertMD($('sidebar').hidden&&!$('quickNew').hidden&&$('reviewJump').closest('header')&&$('reviewJump').offsetWidth>0,'hidden sidebar actions');
        assertFits();
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'f',metaKey:true}));
        assertMD(!$('sidebar').hidden&&document.activeElement===$('find')&&$('reviewJump').closest('aside'),'find opens the sidebar');
        receive({type:'state',task,rows:records,active:null});
        assertMD($('reviewJump').hidden,'clear the pending alert');
        $('view-talk').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));
        assertMD($('view-result').getAttribute('aria-selected')==='true'&&document.activeElement===$('view-result'),'keyboard tabs');
        $('view-result').dispatchEvent(new KeyboardEvent('keydown',{key:'Home'}));
        $('help').focus();performCommand('help');
        assertMD(!$('cover').hidden&&$('sidebar').inert&&document.activeElement===$('close'),'modal focus');
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
        assertMD($('cover').hidden&&!$('sidebar').inert&&document.activeElement===$('help'),'restore focus');
        for(let i=0;i<5;i++)performCommand('larger');
        assertMD(getComputedStyle(document.querySelector('.text.markdown')).fontSize==='26px','large text');
        $('stream').scrollTop=0;assertFits();
        true
        """#,
        #"""
        performCommand('actual');
        assertMD(getComputedStyle(document.querySelector('.text.markdown')).fontSize==='16px','reset text');
        const chat={...demo,updated:400,title:'检查缓存过期逻辑',folder:'/workspace/Orbit',messages:[
          {who:'user',stage:'任务',text:'检查缓存刚好过期时的行为，给出修改建议。',time:22200},
          {who:'codex',stage:'独立提案',model:demo.models.codex,effort:'xhigh',time:22260,
           text:'**建议把过期条件从 \x60>\x60 改成 \x60>=\x60。** 当缓存有效期为 10 秒时，第 10 秒的请求就应该重新加载数据。见 [cache.py:18](src/cache.py:18)。\n\n\x60\x60\x60python\n'+codeText+'\x60\x60\x60'},
          {who:'agy',stage:'交叉评审',model:demo.models.agy,effort:'high',time:22320,
           text:'同意调整判断条件。建议再加两组边界测试，分别覆盖到期前一秒和刚好到期的请求。'}
        ]};
        const sidebarRows=[chat,{...chat,id:'B',title:'对比两种并发策略'}, {...chat,id:'C',title:'补充离线测试',status:'attention'},
          {...chat,id:'D',folder:'/workspace/AgentDuo',title:'优化对话阅读体验'}, {...chat,id:'E',folder:'/workspace/AgentDuo',title:'检查导出格式'}];
        receive({type:'state',started:true,task:chat,rows:sidebarRows,active:null});
        $('stream').scrollTop=0;$('task').blur();
        assertMD(document.querySelector('.row.selected').hasAttribute('aria-current'),'current project');
        assertFits();
        true
        """#,
        #"""
        performCommand('new');
        assertMD(!$('welcome').hidden&&document.activeElement===$('task'),'ready to type');
        assertMD($('welcome').dataset.speaker==='both','dual speaker mark');
        assertFits();
        true
        """#,
        #"""
        $('modelToggle').click();
        document.querySelector('[data-member=codex]').click();
        $('modelDone').click();
        assertMD($('welcome').dataset.speaker==='agy'&&getComputedStyle(document.querySelector('.mark-codex')).display==='none','single speaker mark');
        performCommand('sidebar');
        assertMD($('sidebar').hidden&&$('quickNew').offsetWidth>0,'new button in collapsed toolbar');
        assertFits();
        true
        """#
    ]
    func start() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name:"duo")
        let frame = NSRect(x:0,y:0,width:1070,height:940)
        view = WKWebView(frame:frame, configuration:config)
        view.navigationDelegate = self
        window = NSWindow(contentRect:frame,styleMask:.borderless,backing:.buffered,defer:false)
        window.contentView = view
        view.loadFileURL(ui.appendingPathComponent("index.html"),allowingReadAccessTo:ui)
    }
    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let req = message.body as? [String:Any] else { return }
        switch req["op"] as? String {
        case "start": if req["live"] as? Bool == true {
            starts.append(req["body"] as? String ?? "")
            modes.append((req["mode"] as? String ?? "") + ((req["confirmFull"] as? Bool == true) ? "+" : ""))
            schedules.append(req["schedule"] as? String ?? "")
            if starts.count==2 { roots=req["folders"] as? [String] ?? [] }
        }
        case "mobile":
            if let action = req["action"] as? String, ["allow","revoke"].contains(action) {
                guard req["device"] as? String == "fixture" else { exit(3) }
            }
        case "approve":
            reviews.append((req["token"] as? String ?? "") + ((req["allow"] as? Bool == true) ? "+" : "-"))
        case "copy": copies.append(req["text"] as? String ?? "")
        case "exportMarkdown":
            exports.append(req.count == 2 ? (req["id"] as? String ?? "") : "unexpected export data")
        case "revealFile": files.append(req["path"] as? String ?? "")
        case "previewFile":
            previews.append((req["path"] as? String ?? "") + ":\(req["start"] ?? 0)-\(req["end"] ?? 0)")
        default: break
        }
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.evaluateJavaScript("matchMedia('(prefers-color-scheme: dark)').matches") { value, _ in
            guard (value as? Bool) == dark else { print("Unexpected system appearance");exit(1) }
            self.run(0)
        }
    }
    func run(_ i:Int) {
        if i == checks.count {
            guard starts == ["请比较两组数据。\n保留时间范围。","运行离线测试","测试完全访问","继续","切回只读","部署到测试环境"],
                  modes == ["discuss","edit","full+","full","discuss","full"],
                  schedules == ["serial","serial","parallel","serial","serial","review"],
                  reviews == ["one+","two-"],
                  exports == ["test","test","test"],
                  roots == ["/workspace/AgentDuo","/workspace/tools","/workspace/common","/workspace/docs"],
                  files == ["/tmp/a.md"], copies.count == 5, copies[3] == copies[1],
                  copies[4] == "分析一下今天的数据：\npaper-daily-20261217-230949.json",
                  previews == ["src/cache.py:18-18","/tmp/strategy_review/2026-12-18-plan.md:3-27","/tmp/测试 #1.md:15-15"],
                  copies[2] == "第一项\n第二项\n第三项",
                  copies[0] == "def accept(now, start, ttl):\n    return now - start >= ttl\n",
                  copies[1].contains("```python") else { print("Incorrect copy or file action"); exit(2) }
            print("WebKit including permission grants, manual parallel/serial selection, history and live previews passed")
            exit(0)
        }
        if i == 1 { window.setContentSize(NSSize(width:890,height:620)) }
        if i == checks.count-3 { window.setContentSize(NSSize(width:1160,height:780)) }
        view.evaluateJavaScript(checks[i]) { _, error in
            if let failure = error as NSError? { print("Check \(i)",failure.userInfo); exit(1) }
            DispatchQueue.main.asyncAfter(deadline:.now()+0.25) {
                guard CommandLine.arguments.count > 1 else { self.run(i+1); return }
                self.view.takeSnapshot(with:nil) { image, _ in
                    if let data=image?.tiffRepresentation, let png=NSBitmapImageRep(data:data)?.representation(using:.png,properties:[:]) {
                        let folder=URL(fileURLWithPath:CommandLine.arguments[1])
                        try? png.write(to:folder.appendingPathComponent("markdown-\(i).png"))
                    }
                    self.run(i+1)
                }
            }
        }
    }
}
let preview=Preview()
DispatchQueue.main.async { preview.start() }
DispatchQueue.main.asyncAfter(deadline:.now()+20) { print("Timeout");exit(1) }
app.run()
