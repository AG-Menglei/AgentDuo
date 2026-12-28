'use strict';
const $=id=>document.getElementById(id);
const names={...DuoRoles.names,user:'你'};
const agentKeys=Object.keys(DuoRoles.names);
const statusLabels={running:'协作中',done:'已完成',stopped:'已停止',attention:'待确认',failed:'未完成'};
const shapes={
 phone:'M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM11 18h2',
 sidebar:'M5 4h14a2.5 2.5 0 0 1 2.5 2.5v11A2.5 2.5 0 0 1 19 20H5a2.5 2.5 0 0 1-2.5-2.5v-11A2.5 2.5 0 0 1 5 4ZM9 4v16m-4-12h1m-1 4h1',
 compose:'M12 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-6M9 15l.7-3.7L18 3a2.1 2.1 0 0 1 3 3l-8.3 8.3L9 15Zm8-11 3 3',
 parallel:'M3 7h17m-4-4 4 4-4 4M3 17h17m-4-4 4 4-4 4',
 serial:'M3 12h7m-4-4 4 4-4 4m7-4h8m-4-4 4 4-4 4',
 pair:'M14 5H8a5 5 0 0 0-5 5v9l4-4h3 M10 19h6a5 5 0 0 0 5-5V5l-4 4h-3a5 5 0 0 0-5 5',
 ...DuoRoles.paths,
 plus:'M5 12h14M12 5v14',search:'M20 20l-5-5 M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0',
 reload:'M20 4v6h-6 M20 10a8 8 0 1 0-.7 6',up:'M12 20V4M5 11l7-7 7 7',down:'M6 9l6 6 6-6',
 help:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9.5 9a2.6 2.6 0 1 1 4 2.3Q12 12 12 14m0 3h.01',
 history:'M3 4v6h6M3.5 10A9 9 0 1 1 5 17m7-10v5l3 2',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
 folder:'M3 6a1 1 0 0 1 1-1h5l2.5 2.5H20a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z',
 clip:'M21 11 12 20a6 6 0 1 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7L9 17.4a2 2 0 0 1-2.8-2.8l8-8',
 shield:'M12 3 4 6v5q0 6 8 10 8-4 8-10V6zM9 12l2 2 4-5',
 code:'m7 7-5 5 5 5m10-10 5 5-5 5m-3-13-4 16',
 split:'M6 21v-7a4 4 0 0 1 4-4h7M6 14V3M3 6l3-3 3 3m6 1 3 3-3 3',
 list:'M10 6h10M10 12h10M10 18h10M3 6l1.5 1.5L7 4.5M3 12l1.5 1.5L7 10M4 18h2',
 close:'m6 6 12 12M18 6 6 18',copy:'M9 9h11v11H9zM15 6V4H4v11h2',
 chat:'M4 5h16v12H9l-5 4z'
};
function icon(k){return '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round" stroke-linecap="round"><path d="'+shapes[k]+'"/></svg>'}
for(const key of agentKeys){
 const item=newEl('div','agent'),status=newEl('button','status','检测中');status.id=key;
 item.append(newEl('b','avatar '+key),names[key],status);
 document.querySelector('.connections').append(item);
 const badge=newEl('b','avatar '+key);badge.id=key+'Badge';document.querySelector('.model-badges').append(badge);
 const form=$('modelForm').content.firstElementChild.cloneNode(true);
 form.id=key+'Settings';form.setAttribute('aria-label',names[key]);
 const [model,effort]=form.querySelectorAll('select');
 model.id=key+'Model';model.setAttribute('aria-label',names[key]+' 模型');
 effort.id=key+'Effort';effort.setAttribute('aria-label',names[key]+' 思考强度');
 $('models').append(form);
}
document.querySelectorAll('i[data-icon]').forEach(e=>e.innerHTML=icon(e.dataset.icon));
document.querySelectorAll('.avatar').forEach(e=>e.innerHTML=icon(e.classList[1]));
function newEl(tag,cls,text){const e=document.createElement(tag); if(cls)e.className=cls; if(text!=null)e.textContent=text; return e}
function action(label,cb,cls='secondary'){const b=newEl('button',cls,label);b.onclick=cb;return b}
function send(op,payload={}){window.webkit.messageHandlers.duo.postMessage({op,...payload})}
function copy(text){send('copy',{text})}
let table=[],task=null,selected=null,tab='talk',folderDraft=null,folderOptions=[],files=[],active=null,submitting=false,states={},verified=false,tid,renderStamp='';
let awaiting=null;
let modeDraft=null,scheduleDraft=null,executorDraft=null;
const scheduleNames={review:'指定执行人',parallel:'并行',serial:'串行'};
const selectedSchedule=()=>participants().length>2?'review':scheduleDraft??(task&&task.participants?.length!==1?(task.schedule||'serial'):'review');
function selectedRoles(){
 const keys=participants(),solo=keys.length===1,schedule=solo?'serial':selectedSchedule();
 const choice=executorDraft??task?.executor??'codex';
 const lead=keys.includes(choice)?choice:keys[0];
 const role={participants:keys,schedule,chair:task?.chair||lead};
 if(schedule==='review')role.executor=lead;
 return role
}
function drawSchedule(solo){
 const panel=$('schedule'),running=task?.status==='running',value=selectedSchedule();
 if(running&&panel.parentElement!==$('activity'))$('permissions').before(panel);
 if(!running&&panel.parentElement!==$('notes'))$('notes').append(panel);
 panel.hidden=solo;$('shortcuts').hidden=!solo;
 panel.setAttribute('aria-label',running?'下轮执行方式':'双方执行方式');
 for(const b of panel.querySelectorAll('button')){
  b.disabled=submitting||(participants().length>2&&b.dataset.schedule!=='review');
  b.setAttribute('aria-pressed',String(b.dataset.schedule===value))
 }
}
const modeNames=Object.fromEntries([...document.querySelectorAll('[data-mode]')].map(b=>[b.dataset.mode,b.querySelector('strong').textContent]));
const selectedMode=()=>modeDraft??task?.mode??'full';
function toggleAccess(open){
 if(open)toggleModels(false);
 $('accessMenu').hidden=!open;
 $('mode').setAttribute('aria-expanded',String(open))
}
function drawAccess(mode){
 const running=task?.status==='running', holder=$('permissions'), anchor=running?$('stop'):$('send');
 if(holder.nextElementSibling!==anchor){
  toggleAccess(false);anchor.before(holder)
 }
 holder.dataset.value=mode;
 $('mode').disabled=submitting;
 $('mode').querySelector('span').textContent=(running?'下轮 · ':'')+modeNames[mode];
 $('mode').title=running?'本轮为'+modeNames[task.mode]+'。切换仅对下一轮生效。':'选择工作权限';
 $('accessTitle').textContent=running?'下轮权限 · 本轮仍为'+modeNames[task.mode]:'工作权限';
 const s=selectedRoles();
 $('editScope').textContent=(s.executor?'仅 '+names[s.executor]:'仅主持人')+' 可修改所选目录，额外命令权限逐次确认。';
 $('fullScope').textContent=s.executor?'仅 '+names[s.executor]+' 可在沙盒外执行命令、联网和部署，无需逐次确认。其他参与者只读。'
  :'所选参与者均可修改项目外文件、联网和执行命令。无需逐次确认。';
 for(const b of holder.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
}
const folded=new Set();
const drafts=new Map();
const catalogs=Object.fromEntries(agentKeys.map(k=>[k,null]));
const defaultEfforts=Object.fromEntries(agentKeys.map(k=>[k,[]]));
const effortNames={none:'None',minimal:'Minimal',low:'Low',medium:'Medium',high:'High',xhigh:'XHigh（极高）',max:'Max',ultra:'Ultra',persistent:'Persistent'};
let modelDraft=null,participantDraft=null,newTaskDefaults=null;
function participants(){
 return participantDraft||task?.participants||agentKeys
}
function toggleModels(open){
 if(open)toggleAccess(false);
 $('modelPanel').hidden=!open;
 $('modelToggle').setAttribute('aria-expanded',String(open));
}
const narrowFooter=matchMedia('(max-width: 1100px)');
narrowFooter.addEventListener('change',modelSummary);
function modelSummary(){
 const keys=participants(),solo=keys.length===1;
 const text=keys.map(k=>{
  const {model,effort}=selectedSettings(k);
  const name=modelInfo(k,model)?.name||model||'跟随 CLI';
  const level=effort==='xhigh'?'极高':effortNames[effort];
  return name+(level?' · '+level:'')
 }).join('  /  ');
 for(const k of agentKeys)$(k+'Badge').hidden=!keys.includes(k);
 const {executor}=selectedRoles();
 $('modelMode').textContent=solo?'仅 '+names[keys[0]]:executor?names[executor]+' 执行':'共同协作';
 $('modelBrief').textContent=narrowFooter.matches&&!solo
   ?text.replace(/\bGPT-(\d+(?:\.\d+)*)-/gi,'$1 ').replace(/\bGemini \d+(?:\.\d+)*[ -]/gi,'')
   :text;
 $('modelToggle').title='选择参与者、模型和思考强度\n'+text;
 $('modelToggle').setAttribute('aria-label',$('modelMode').textContent+'，'+text+'，选择参与者和模型');
 $('modelToggle').disabled=submitting;
}
function routing(){
 const s=selectedRoles(),keys=s.participants,solo=keys.length===1;
 DuoRoles.picker($('participants'),{all:agentKeys,names,icon,settings:s,locked:!!task,disabled:submitting,onChange:change=>{
  if(change.participants){
   participantDraft=change.participants;scheduleDraft=change.schedule;$('shareHistory').checked=false
  }
  executorDraft=change.executor;
  showModels();inputs()
 }});
 $('models').classList.toggle('solo',solo);
 $('roleHint').textContent=solo?'再选一个图标可开启协作':s.executor?'点图标选人，点角色切换执行人':task?'点图标选人，原主持人保持不变':'点图标选人，点角色切换主持人';
 const n=keys.length;
 $('calls').textContent=solo?'直接回答 · 1 次调用':s.executor?'执行与复核 · '+(2*n)+'–'+(3*n)+' 次调用':'讨论与验收 · 8–10 次调用';
 $('welcome').dataset.speaker=solo?keys[0]:'both';
 $('headline').textContent=solo?'想问 '+names[keys[0]]+' 什么？':'这次一起解决什么？';
 const pending=keys.filter(k=>task?.pendingHistory?.includes(k));
 $('sync').hidden=!pending.length;
 if(!pending.length)$('shareHistory').checked=false;
 $('shareHistory').disabled=submitting;
 $('syncLabel').textContent='向 '+pending.map(k=>names[k]).join('、')+' 补发此前未收到的单聊原文（含附件）';
 modelSummary();
}
function selectedSettings(key){
 if(modelDraft?.[key])return modelDraft[key];
 if(!task&&newTaskDefaults?.[key])return newTaskDefaults[key];
 const model=task?.models?.[key]||'';
 // Older tasks stored the complete Antigravity CLI ID, including its level.
 if(key==='agy'&&model&&!task.efforts?.agy&&!modelInfo(key,model)){
  for(const row of catalogs.agy||[]){
   const effort=row.efforts?.find(level=>row.id+'-'+level===model);
   if(effort)return {model:row.id,effort};
  }
 }
 return {model,effort:task?.efforts?.[key]||''}
}
function modelInfo(key,id){
 return id?catalogs[key]?.find(row=>row.id===id):{efforts:defaultEfforts[key]}
}
function showEffort(key){
 const {model,effort}=selectedSettings(key), info=modelInfo(key,model);
 const menu=$(key+'Effort'), levels=info?.efforts||[];
 menu.replaceChildren();
 if(!info?.requiresEffort&&!(key==='agy'&&!info&&effort)){
  const label=levels.length||effort?'跟随 CLI':!model&&key==='agy'?'请先选模型':'随模型';
  menu.add(new Option(label,''));
 }
 for(const [level,name] of Object.entries(effortNames)){
  if(levels.includes(level))menu.add(new Option(name,level));
 }
 if(effort&&!levels.includes(effort)){
  menu.add(new Option((catalogs[key]?.length?'未列出 · ':'')+(effortNames[effort]||effort),effort));
 }
 menu.value=effort;
 menu.disabled=submitting||!participants().includes(key)||(!levels.length&&menu.options.length===1);
 menu.title=!model&&key==='codex'?'跟随 CLI 时仅列出所有 Codex 模型共有的强度':menu.selectedOptions[0]?.text||'';
}
function showModels(keys=agentKeys){
 routing();
 for(const key of keys){
  const menu=$(key+'Model'), rows=catalogs[key], id=selectedSettings(key).model;
  let label='跟随 CLI';
  if(!rows)label+=' · 加载中…';
  else if(!rows.length)label+=states[key]==='login'?' · 请登录':' · 列表不可用';
  menu.replaceChildren(new Option(label,''));
  for(const row of rows||[])menu.add(new Option(row.name,row.id));
  if(id&&!rows?.some(row=>row.id===id))menu.add(new Option((rows?.length?'未列出 · ':'')+id,id));
  menu.value=id;
  menu.title=id||'由 '+names[key]+' CLI 决定模型';
  if(rows&&!rows.length)menu.title+='。点击左下角的刷新按钮重新获取模型列表。';
  $(key+'Settings').hidden=!participants().includes(key);
  menu.disabled=submitting||$(key+'Settings').hidden;
  showEffort(key);
 }
}
function modelLabel(model,effort){
 return (model||'跟随 CLI')+(effort?' · '+(effortNames[effort]||effort):'')
}
function toast(t){$('toast').textContent=t;$('toast').hidden=false;clearTimeout(tid);tid=setTimeout(()=>$('toast').hidden=true,4300)}
let dialogOrigin;
function hide(){
 if($('cover').hidden)return;
 $('cover').hidden=true;
 for(const el of [$('sidebar'),document.querySelector('main')])el.inert=false;
 if(dialogOrigin?.isConnected)dialogOrigin.focus({preventScroll:true});
 dialogOrigin=null
}
function dialog(title){
 toggleModels(false);toggleAccess(false);
 if($('cover').hidden)dialogOrigin=document.activeElement;
 const root=$('info'),heading=newEl('h2','',title);heading.id='dialogTitle';
 $('panel').classList.remove('file-preview');root.replaceChildren(heading);
 $('cover').hidden=false;
 for(const el of [$('sidebar'),document.querySelector('main')])el.inert=true;
 $('close').focus({preventScroll:true});$('panel').scrollTop=0;
 return root
}
function previewFile(data){
 if(data.id!==selected)return;
 const {path,first,start,end,lines}=data;
 const range=start===end?String(start):start+'–'+end;
 const root=dialog(path.split('/').pop()+' · 第 '+range+' 行');
 $('panel').classList.add('file-preview');
 root.append(newEl('div','file-path',path));
 if(lines){
  const box=newEl('div','source-lines');
  box.tabIndex=0;box.setAttribute('aria-label','当前文件内容');
  lines.forEach((line,i)=>{
   const n=first+i, row=newEl('div',n>=start&&n<=end?'cited':'',line||'\n');
   row.dataset.line=n;box.append(row);
  });
  root.append(box,action('复制引用行',()=>copy(lines.slice(start-first,end-first+1).join('\n'))));
  const target=box.querySelector('.cited');
  if(target)box.scrollTop=Math.max(0,target.offsetTop-2*target.offsetHeight);
 }else root.append(newEl('p','warning',data.notice));
 root.append(action('在 Finder 中显示',()=>send('revealFile',{id:data.id,path})));
 $('panel').scrollTop=0;
}
function help(){
 const p=dialog('如何使用 AgentDuo');
 const sections=[
 ['窗口与快捷键','⌘N 新建任务，⌘F 查找项目或任务，⌃⌘S 显示或隐藏侧栏。按 ⌘+ 或 ⌘− 调整对话字号，⌘0 还原。按回车发送，Shift + 回车换行。⇧⌘E 导出对话。'],
 ['选择本轮参与者','点击输入框底部的模型按钮，点图标选人，并调整模型和思考强度。选“仅 Codex”或“仅 Antigravity”只调用一次所选模型，另一端无需登录。'],
 ['指定执行人','点 AI 图标选择参与者，再点「只读评审」将该 AI 设为执行人。执行人先列计划，核实质疑后执行，其他参与者只读质疑和验收。必要时再修订和复核一次。完全访问时只有执行人可写入和按要求部署。'],
 ['并行或串行','需要两份独立方案时，可在输入框下方切换。并行让双方同时分析，串行让双方轮流执行。运行中切换在下轮生效。主持人综合交付，另一方独立验收。'],
 ['模型与思考强度','新任务使用 GPT-6.3-Astra 极高和 Gemini 4 Neon High。可为当前任务更换模型和强度，追问时会沿用上次选择。“跟随 CLI”沿用命令行设置。左下角的刷新按钮可更新列表。'],
 ['Antigravity 执行过程','在“全部讨论”里点击工具行，可查看命令、参数、返回结果和错误。回复上方的“执行过程”可以随时展开。详情仅存本机，分享前请检查是否包含敏感信息。'],
 ['项目与文件夹','点击输入框左下角的文件夹按钮，可多选目录。主文件夹决定历史分组，项目旁的加号可新建任务。追问时可以调整附加文件夹。未选目录的对话放在“未分组”。'],
 ['切换工作权限','底栏可切换只读分析、项目内编辑、完全访问。新对话默认选完全访问，首次发送前需确认。运行中切换只影响下一轮。若要立即中断当前执行，请点停止任务。'],
 ['文件和命令','完全访问允许在项目外修改文件、联网和执行命令，命令免审批。并行和串行的完全访问都会授权双方。需要限制写入时请选择「指定执行人」。停止任务不会撤销已有改动。'],
 ['消息与隐私','每次可附加合计 8 MiB 的 UTF-8 文本。单聊只发给所选一方。切换时可勾选补发单聊原文与附件。已有会话会保留上下文，后续回复可能引用此前信息。需要隔离内容时请新建任务并使用独立目录。历史在本机明文保存。'],
 ['查看和导出对话','右上方的“会话记录”提供原生会话入口和本地文件。点击“导出 Markdown”可将全部已保存的消息另存为 .md 文件，包含单聊和文本附件，不含工具日志和原始通信。']
 ];
 sections.forEach(([h,t])=>p.append(newEl('h3','',h),newEl('p','',t)));
}
function logs(){
 if(!task)return;
 const p=dialog('会话记录');
 p.append(newEl('h3','','共享记录'),newEl('p','','完整讨论和原始通信保存在这台 Mac 上，两端的原生聊天各自保留收到与发出的消息。'),
 newEl('div','path',task.transcript),action('在 Finder 中显示',()=>send('reveal',{id:task.id})),action('复制完整讨论',()=>copy(task.messages.map(m=>'【'+names[m.who]+' · '+m.stage+'】\n'+m.text).join('\n\n'))),action('复制记录路径',()=>copy(task.transcript)),action('原始 JSON',()=>send('reveal',{id:task.id,raw:true})));
 for(const k of agentKeys){
  if(!task.sessions[k]&&task.participants&&!task.participants.includes(k))continue;
  p.append(newEl('h3','',names[k]+(task.models?' · '+modelLabel(task.models[k],task.efforts?.[k]):'')));
  const sid=task.sessions[k];if(!sid){p.append(newEl('p','','尚未收到会话编号'));continue}
  p.append(newEl('div','path',sid));
  if(k==='codex'){p.append(action('在 Codex 打开',()=>send('codex',{id:task.id})))}
  else if(k==='agy'){
   p.append(newEl('p','','在 Antigravity 输入 @conversation，搜索本任务的编号或关键词。也可以在任务结束后复制命令，到终端继续原会话。'));
   if(task.resume)p.append(action('复制终端命令',()=>copy(task.resume)));
  }
  p.append(action('复制会话 ID',()=>copy(sid)));
 }
 p.append(newEl('h3','','共享任务编号'),action('复制任务 ID',()=>copy(task.id)));
}
function health(){
 states={};
 for(const key of agentKeys){
  $(key).className='status';$(key).textContent='检测中';catalogs[key]=null;defaultEfforts[key]=[];
 }
 showModels();send('health')
}
function check(key){
 const p=dialog(names[key]+' 连接');
 const messages={
  ready:'CLI 已登录。每个任务使用独立会话，后续讨论沿用原会话。',
  login:'请在终端完成账号登录，然后重新检测。',
  unavailable:'未找到 '+names[key]+' CLI 或检测超时。无需打开桌面 App。请安装命令行工具，确认终端能运行 '+key+' --version，再点击重新检测。'
 };
 p.append(newEl('p','',messages[states[key]]||'正在检测，请稍候。'));
 if(states[key]==='login')p.append(action('打开登录终端',()=>{send('login',{key});hide()}));
 p.append(action('重新检测',()=>{health();hide()}))
}
const baseName=path=>path.split('/').pop()||path;
const rootsOf=row=>row?.folders??(row?.folder?[row.folder]:[]);
const chosenFolders=()=>folderDraft??rootsOf(task);
function projectTask(path){
 if(submitting)return;
 select(null);
 folderDraft=path?[path]:[];folderOptions=[];
 inputs();$('task').focus()
}
function projectFolders(scroll=0){
 toggleModels(false);
 const selectedPaths=chosenFolders(), primary=selectedPaths[0];
 const options=new Set([...(primary?[primary]:[]),...folderOptions,...selectedPaths]);
 if(primary)for(const row of table){
  if(rootsOf(row)[0]===primary)for(const path of row.knownFolders||rootsOf(row))options.add(path);
 }
 folderOptions=[...options];
 const root=dialog('项目文件夹');
 const locked=!!rootsOf(task).length;
 const note=locked?'主文件夹已固定。可调整本轮使用的附加文件夹。':'主文件夹决定左侧的项目分组和命令默认执行位置。';
 root.append(newEl('p','',note));
 const list=newEl('div','folder-list');
 for(const path of options){
  const main=path===primary, line=newEl('div','folder-line'), label=newEl('label'), box=newEl('input');
  box.type='checkbox';box.checked=selectedPaths.includes(path);box.disabled=main&&locked;
  box.onchange=()=>{
   folderDraft=box.checked?[...selectedPaths,path]:selectedPaths.filter(v=>v!==path);
   inputs();projectFolders(list.scrollTop)
  };
  const info=newEl('span');
  info.append(newEl('strong','',baseName(path)),newEl('small','',path));
  label.append(box,info);line.append(label);
  if(main)line.append(newEl('span','phase','主文件夹'));
  else if(!locked)line.append(action('设为主目录',()=>{
   folderDraft=[path,...selectedPaths.filter(p=>p!==path)];inputs();projectFolders()
  },'make-primary'));
  list.append(line)
 }
 root.append(list);
 if(task)root.append(newEl('p','minor','取消勾选不会清除原会话中已有的内容。已选父目录仍包含其子目录。'));
 const bar=newEl('div','folder-actions');
 bar.append(action('添加文件夹…',()=>send('pickFolder')),newEl('span','stretch'),
  newEl('span','minor','已选 '+selectedPaths.length+' 个'),action('完成',()=>{hide();$('task').focus()},'confirm'));
 root.append(bar);list.scrollTop=scroll
}
function addFolders(paths){
 if(!paths.length||task?.status==='running'||submitting)return;
 folderDraft=[...new Set([...chosenFolders(),...paths])];
 inputs();projectFolders()
}
function drawRows(){
 const root=$('list'), s=$('find').value.trim().toLowerCase();
 const prior=root.contains(document.activeElement)?document.activeElement.dataset.ref:null;
 const scroll=root.scrollTop;
 root.replaceChildren();
 const groups=new Map();
 for(const r of table){
  const key=rootsOf(r)[0]||'';
  if(!groups.has(key))groups.set(key,[]);
  groups.get(key).push(r)
 }
 const labels=[...groups.keys()].map(baseName);
 for(const [key,rows] of groups){
  const name=key?baseName(key):'未分组';
  const matched=(key||name).toLowerCase().includes(s)?rows:rows.filter(r=>r.title.toLowerCase().includes(s));
  if(!matched.length)continue;
  const group=newEl('div','project'), head=newEl('div','project-head'), open=!!s||!folded.has(key);
  const toggle=action('',()=>{
   if(s)return;
   if(open)folded.add(key);else folded.delete(key);
   drawRows()
  },'project-toggle');
  toggle.title=key||'使用独立空目录的对话';toggle.setAttribute('aria-expanded',String(open));
  toggle.dataset.ref='group:'+key;
  toggle.innerHTML=icon('down')+icon('folder');
  const label=newEl('span','',name);
  if(key&&labels.indexOf(name)!==labels.lastIndexOf(name))label.append(newEl('small','',' · '+baseName(key.slice(0,key.lastIndexOf('/'))||'/')));
  toggle.append(label,newEl('small','',String(matched.length)));
  const plus=action('',()=>projectTask(key),'project-add');
  plus.dataset.ref='add:'+key;
  plus.title='在「'+name+'」新建任务';plus.setAttribute('aria-label',plus.title);plus.innerHTML=icon('plus');
  head.append(toggle,plus);group.append(head);
  if(open)for(const r of matched){
   const b=action('',()=>select(r.id),'row'+(selected===r.id?' selected':''));
   b.dataset.ref=r.id;
   if(selected===r.id)b.setAttribute('aria-current','page');
   b.append(newEl('span','',r.title));
   if(!['done','stopped'].includes(r.status))b.append(newEl('em',r.status,statusLabels[r.status]));
   b.title=r.title+' · '+statusLabels[r.status]+' · '+new Date(r.updated*1000).toLocaleString('zh-CN');
   group.append(b)
  }
  root.append(group)
 }
 if(!root.children.length)root.append(newEl('div','empty',s?'没有匹配的任务':'新任务会按项目显示在这里。'));
 root.scrollTop=scroll;
 if(prior)[...root.querySelectorAll('[data-ref]')].find(b=>b.dataset.ref===prior)?.focus({preventScroll:true});
}
function inputs(){
 const mode=selectedMode(),s=selectedRoles();
 const keys=s.participants,solo=keys.length===1;
 const review=!!s.executor,chair=s.executor||s.chair;
 const canWrite=mode==='full'||(mode==='edit'&&keys.includes(chair));
 const serial=selectedSchedule()==='serial';
 $('intro').textContent=solo?'由所选模型直接回答，随时可以再选其他 AI。'
  :review?DuoRoles.describe(s,names)+'。'
  :serial?keys.map(k=>names[k]).join(' 和 ')+' 轮流执行，互相复核后交付。'
  :keys.map(k=>names[k]).join(' 和 ')+' 并行提案、互相质疑，再共同交付。';
 drawAccess(mode);drawSchedule(solo);
 const paths=chosenFolders(), button=$('folder'), count=button.querySelector('small');
 button.querySelector('span').textContent=paths.length?baseName(paths[0]):'工作目录';
 button.title=paths.length?'管理项目文件夹\n'+paths.join('\n'):'选择项目文件夹（可多选）';
 count.hidden=paths.length<2;count.textContent='+'+(paths.length-1);
 button.disabled=submitting;
 const role=solo?'':names[chair]+(review?' 执行':' 主持');
 const access=(role?role+' · ':'')+(canWrite?modeNames[mode]:modeNames.discuss);
 $('context').textContent=task?role:'';
 $('context').title=task?access+' · '+(paths.join('\n')||task.folder):'';
 $('context').classList.toggle('writable',!!task&&canWrite);
 const attachments=$('attached');attachments.replaceChildren();
 function tag(path,remove){
  const b=action('',remove,'tag');b.title=path+' · 点击移除';const x=newEl('i');x.innerHTML=icon('close');b.append(newEl('span','',path.split('/').pop()||path),x);attachments.append(b);
 }
 files.forEach((f,i)=>tag(f,()=>{files.splice(i,1);inputs()}));
 const target=solo?'本轮仅发给 '+names[keys[0]]+'。':'本轮发给双方。';
 const scope=canWrite?(mode==='full'?(solo?'可访问项目外文件，命令无需逐次确认。':serial?'双方轮流执行，命令免审批。':'双方都能写入，改文件请选串行。')
  :names[chair]+' 可编辑所选目录，额外权限将提示确认。')
  :mode!=='discuss'?'本轮只读，仅原主持人 '+names[chair]+' 可写入。':'仅查看和分析，不修改项目。';
 const sharing=!$('sync').hidden&&$('shareHistory').checked;
 const summary=review?DuoRoles.describe(s,names)+'。'+(mode==='full'?'命令免审批。':mode==='edit'?'限项目内编辑。':'本轮仅分析。'):target+scope;
 $('notice').textContent=(sharing?'将补发此前单聊及附件。':'')+summary;
 $('notice').classList.toggle('sharing',sharing);
 $('notice').classList.toggle('parallel-risk',!solo&&selectedSchedule()==='parallel'&&mode==='full');
 $('send').disabled=submitting||(!task&&!newTaskDefaults)||!$('task').value.trim();
 resizeComposer();
 $('task').placeholder=solo?'向 '+names[keys[0]]+' 提问…':review?'直接描述目标，无需指定执行人…':task?'继续追问，双方将沿用各自的原会话…':'描述任务、预期结果和需要遵守的限制…';
}
function resizeComposer(){
 const area=$('task');
 area.style.height='';area.rows=task?1:3;
 if(area.scrollHeight>area.clientHeight)area.style.height=area.scrollHeight+'px';
}
window.addEventListener('resize',resizeComposer);
const phoneAction=(action,extra={})=>send('mobile',{action,...extra});
$('phone').onclick=()=>{
 const box=newEl('div','','读取连接状态…');box.id='phoneSettings';
 dialog('连接手机').append(box);phoneAction('status')
};
function showPhone(data){
 const count=data.devices?.filter(d=>d.allowed).length;
 $('phone').querySelector('small').textContent=data.starting?'正在开启':data.enabled?(count?'已授权 '+count:'已开启'):'';
 const box=$('phoneSettings');
 if(!box||$('cover').hidden){
  if(data.error)toast(data.error);
  return
 }
 box.replaceChildren();
 if(data.error)box.append(newEl('div','warning',data.error));
 if(data.starting){
  box.append(newEl('p','','正在准备 HTTPS 证书，首次签发可能需要一两分钟。可关闭此窗口继续工作。'),
   action('取消开启',()=>phoneAction('disable')));return
 }
 if(!data.enabled){
  box.append(newEl('p','','Mac 和手机使用同一账号连接 Tailscale，并开启 MagicDNS 和 HTTPS。保持 Mac 唤醒和 AgentDuo 运行。'),
   newEl('p','','首次签发 HTTPS 证书时，设备的完整 ts.net 域名会进入公开证书透明日志。服务只监听 Tailscale 私网地址。'),
   action('开启手机连接',()=>phoneAction('enable'),'confirm'));return
 }
 const link=newEl('div','pair-link'),steps=newEl('div');
 if(data.qr){
  const qr=newEl('img');qr.src=data.qr;qr.alt='用手机相机扫码打开';link.append(qr)
 }
 steps.append(newEl('strong','','先允许设备，再用相机扫码'),
  action(data.url,()=>copy(data.url),'pair-url'),newEl('small','','点击地址复制 · 可在 Safari 中添加到主屏幕'));
 link.append(steps);box.append(link);
 box.append(newEl('div','warning','授权后，这台手机无需额外验证即可查看全部会话和附件内容、编辑项目、审批命令，也能自行开启完全访问，在沙盒外执行命令。只允许你信任的设备。'));
 for(const device of data.devices){
  const row=newEl('div','phone-row'),label=newEl('div');
  label.append(newEl('strong','',device.name),newEl('small','',device.ip+' · '+(device.online?'在线':'离线')));
  const act=()=>phoneAction(device.allowed?'revoke':'allow',{device:device.id});
  const grant=action(device.allowed?'撤销授权':'允许连接',act,device.allowed?'secondary':'confirm');
  grant.disabled=!!data.checking&&!device.allowed;
  row.append(label,grant);box.append(row)
 }
 if(!data.devices.length)box.append(newEl('p','','尚未发现同账号的手机，请检查 Tailscale 连接后刷新。'));
 const refresh=action(data.checking?'正在检查设备…':'刷新设备',()=>phoneAction('refresh'));
 refresh.disabled=!!data.checking;
 box.append(refresh,action('添加项目…',()=>send('pickMobile')),
  action('关闭手机连接',()=>phoneAction('disable')));
 for(const path of data.extra)box.append(newEl('p','pair-path',path));
 box.append(newEl('p','pair-note','可选项目包括历史会话中的目录和这里添加的目录。关闭连接或退出应用会清除设备授权和临时项目列表。撤销授权不会停止已经提交的任务。'))
}
$('sample').onclick=()=>select('4b23c9fa-7f6c-4bf2-8e43-34a83f1ac28c');
$('try').onclick=()=>select(null);
function select(id){
 if(submitting)return;
 $('toast').hidden=true;
 toggleModels(false);toggleAccess(false);
 drafts.set(selected,{text:$('task').value,files,folderDraft,folderOptions,models:modelDraft,participants:participantDraft,mode:modeDraft,schedule:scheduleDraft,executor:executorDraft});
 const draft=drafts.get(id);
 modeDraft=draft?.mode??null;scheduleDraft=draft?.schedule??null;executorDraft=draft?.executor??null;
 $('task').value=draft?.text||'';files=draft?.files||[];folderDraft=draft?.folderDraft??null;folderOptions=draft?.folderOptions||[];modelDraft=draft?.models||null;
 participantDraft=draft?.participants||null;$('shareHistory').checked=false;
 selected=id;tab='talk';renderStamp='';hide();
 if(!id){task=null;draw();$('task').focus()}else{$('send').disabled=true}
 send('get',{id})
}
function dispatchTask(request){
 if(submitting||request.id!==selected||request.version!==task?.updated||active)return toast('对话已变化，请核对后重新发送。');
 submitting=true;showModels();inputs();send('start',request)
}
function confirmAccess(request){
 const root=dialog('为本次对话开启完全访问？');
 const actors=DuoRoles.writers(request).map(key=>names[key]).join(' 和 ');
 const policy=request.executor?'可按要求部署。'+DuoRoles.others(request).map(k=>names[k]).join('、')+' 只读质疑和验收，不能写入或部署。'
  :request.schedule==='serial'?'双方会轮流执行，避免同时写入。':'并行时双方都有写权限，改文件请先切换为串行。';
 root.append(newEl('p','',actors+' 将在本轮所有参与阶段获得完全访问权限。'+(request.participants.length>1?policy:'')),
  newEl('div','warning','可在沙盒外执行命令、联网，读取、修改或删除项目以外的文件。命令不会逐条询问，操作可能无法撤销。'),
  newEl('p','', '授权仅在本对话有效。切换到其他档位后会清除授权。新增完全访问者时需要再次确认。'));
 const buttons=newEl('div','access-actions');
 const back=action('取消',()=>{hide();$('task').focus()});
 const confirm=action('开启并发送',()=>{
  if($('cover').hidden||!confirm.isConnected||selectedMode()!=='full')return;
  hide();dispatchTask({...request,confirmFull:true})
 },'confirm');
 buttons.append(back,confirm);root.append(buttons);back.focus()
}
function submit(){
 if(!task&&!newTaskDefaults)return;
 if((task?.id||null)!==selected||task?.sample||submitting||!$('task').value.trim()||task?.status==='running')return;
 if(!$('cover').hidden)return;
 toggleModels(false);toggleAccess(false);
 if(active)return toast('已有任务在执行，当前草稿会保留在此窗口。');
 const mode=selectedMode();
 const folders=chosenFolders(), folder=folders[0]||'';
 if(mode==='edit'&&!folder){toast('项目内编辑需要先选择工作目录。');send('pickFolder');return}
 const keys=participants();
 for(const k of keys)if(states[k]!=='ready')return check(k);
 const models={},efforts={};
 for(const key of agentKeys){
  const {model,effort}=selectedSettings(key);
  models[key]=model;efforts[key]=effort;
 }
 const request={id:selected,body:$('task').value,files,folder,folders,mode,models,efforts,version:task?.updated,live:true,
  ...selectedRoles(),shareHistory:!$('sync').hidden&&$('shareHistory').checked};
 if(mode==='full'&&(task?.mode!=='full'||DuoRoles.writers(request).some(k=>!task.fullAccessAgents?.includes(k))))return confirmAccess(request);
 dispatchTask(request)
}
// Keep the same disclosure nodes across stream updates and the handoff to history.
const activityViews=new Map();
const toolNames=new Map(Object.entries({
 read:'读取文件',read_file:'读取文件',view_file:'读取文件',list_dir:'查看目录',
 search:'搜索',grep_search:'搜索文件',find_by_name:'查找文件',search_web:'搜索网页',
 execute:'执行命令',run_command:'执行命令',command_status:'查看命令状态',
 edit:'修改文件',edit_file:'修改文件',write_file:'写入文件',write_to_file:'写入文件',
 replace_file_content:'修改文件',multi_replace_file_content:'修改文件',
 delete:'删除',move:'移动',fetch:'获取内容',other:'工具调用'
}));
const stepLabels=new Map(Object.entries({
 pending:'等待中',running:'进行中',done:'完成',failed:'失败',
 cancelled:'已取消',denied:'已拒绝',unfinished:'结果未知'
}));
function activityFields(step){
 const time=new Date(step.started*1000).toLocaleTimeString('zh-CN',{hour12:false});
 const seconds=step.seconds??(step.finished!=null?Math.max(0,step.finished-step.started):null);
 const fields=[['开始时间',time+(seconds==null?'':'  ·  '+seconds.toFixed(2)+' 秒')],
  ['工具',step.name],['说明',step.title],['位置',step.locations],['参数',step.input],
  ['错误',step.error],['返回结果',step.output],['内容',step.content===step.output?null:step.content]];
 if(!step.output&&!step.content&&!step.error&&step.state==='done')fields.push(['返回结果','此步骤没有返回可显示的文本。']);
 return fields
}
function updateStep(node,step){
 const label=step.kind==='analysis'?'分析':step.kind==='checkpoint'?'检查点':step.kind==='plan'?'执行计划':step.kind==='note'?'进度说明':
  toolNames.get(step.name)||step.name||'工具调用';
 const target=step.target||step.title||(['note','plan'].includes(step.kind)?step.output:'');
 const summary=node.firstChild;
 summary.children[0].textContent=label;
 summary.children[1].textContent=target;
 summary.children[2].textContent=stepLabels.get(step.state)||'';
 node.dataset.state=step.state;
 node.step=step;
 if(node.open)renderFields(node)
}
function renderFields(node){
 const step=node.step,body=node.lastChild;
 const fields=activityFields(step).filter(([,value])=>value);
 const nodes=[];
 for(const [name,value] of fields){
  const part=newEl('div','step-field');
  part.append(newEl('b','',name),newEl('pre','',value));
  nodes.push(part)
 }
 const positions=Array.from(body.querySelectorAll('pre'),p=>p.scrollTop);
 body.replaceChildren(...nodes);
 body.querySelectorAll('pre').forEach((p,i)=>p.scrollTop=positions[i]||0)
}
function newStep(step){
 const simple=step.kind==='analysis'||step.kind==='checkpoint';
 const node=newEl(simple?'div':'details','activity-step');
 const summary=newEl(simple?'div':'summary','step-title');
 summary.append(newEl('strong'),newEl('span','step-target'),newEl('small'));
 node.append(summary);
 if(!simple){
  node.append(newEl('div','step-fields'));
  node.addEventListener('toggle',()=>{
   if(node.open)renderFields(node);
   else node.lastChild.replaceChildren()
  })
 }
 return node
}
function activityView(m,live){
 const steps=live?m.steps:task.activities?.[m.activityId];
 if(!m.activityId||!steps?.length)return null;
 let view=activityViews.get(m.activityId);
 if(!view){
  view=newEl('details','activity-log');
  view.open=live;
  const head=newEl('summary');
  head.append(newEl('b','','执行过程'),newEl('span'),newEl('small'));
  view.append(head,newEl('div','step-list'));
  activityViews.set(m.activityId,view)
 }
 const head=view.firstChild,list=view.lastChild;
 if(!live&&view.wasLive&&!list.querySelector('details[open]'))view.open=false;
 view.wasLive=live;
 if(view.steps===steps)return view;
 view.steps=steps;
 const follow=live&&list.scrollHeight-list.clientHeight-list.scrollTop<28&&!list.querySelector('details[open]');
 const failures=steps.filter(s=>['failed','denied'].includes(s.state)).length;
 head.children[1].textContent=steps.length+' 步 · '+steps.filter(s=>s.kind==='tool').length+' 次工具调用';
 head.lastChild.textContent=failures?failures+' 次失败或拒绝':'';
 steps.forEach((step,i)=>{
  let node=list.children[i];
  if(!node){node=newStep(step);list.append(node)}
  if(!step.revision||step.revision!==node.step?.revision||step.state!==node.step?.state)updateStep(node,step)
 });
 if(follow)list.scrollTop=list.scrollHeight;
 return view
}
function entry(m,wire){
 const outgoing=!wire&&m.who==='user';
 const el=newEl('article',outgoing?'outgoing':'');
 const content=newEl('div','words'), head=newEl('div','line'), c=action('',()=>copy(wire?JSON.stringify(m,null,2):m.text),'copy');
 const time=newEl('time','',new Date(m.time*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}));
 c.title='复制原文';c.setAttribute('aria-label','复制'+names[m.who]+'的'+m.stage+'原文');c.innerHTML=icon('copy');
 if(outgoing){
  el.setAttribute('aria-label','你的消息');
  const route=m.participants?.length===1?' · 仅 '+names[m.participants[0]]:'';
  const label=m.stage+route+(m.shareHistory?' · 同步单聊':'')+(m.mode?' · '+modeNames[m.mode]:'')+(m.executor?' · '+names[m.executor]+' 执行':scheduleNames[m.schedule]?' · '+scheduleNames[m.schedule]:'');
  head.append(c,time,newEl('span',route||m.shareHistory?'recipient':'',label));
 }else{
  const a=newEl('b','avatar '+m.who);a.innerHTML=icon(m.who);
  head.append(a,newEl('b','',names[m.who]),newEl('span','phase',m.stage));
  if(m.model||m.effort){const model=newEl('span','modelName',modelLabel(m.model,m.effort));model.title=model.textContent;head.append(model)}
  head.append(c,time);
 }
 const log=activityView(m,false);
 if(log)content.append(log);
 if(m.activityOnly)c.hidden=true;
 if(wire){
  const detail=newEl('details');detail.append(newEl('summary','','发给 '+names[m.who]+' 的完整原文'),newEl('pre','',m.prompt));
  content.append(detail,newEl('div',m.error?'warning':'text',m.error||m.response||'尚未收到完整回复。'))
 }else if(!m.activityOnly){
  const text=newEl('div','text');
  if(outgoing)text.textContent=m.text;
  else renderMarkdown(text,m.text,task.id);
  content.append(text)
 }
 if(m.notice)content.append(newEl('div','warning',m.notice));
 el.append(head,content);return el;
}
function liveClocks(){
 for(const clock of $('live').querySelectorAll('time')){
  const sec=Math.max(0,Math.floor(Date.now()/1000-Number(clock.dataset.since)));
  clock.textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0')
 }
}
function drawApproval(){
 const root=$('approval'), jump=$('reviewJump');
 const pending=task?.status==='running'&&active===selected&&task.id===selected?task.live?.approvals||[]:[];
 const current=pending[0];
 if(active&&selected===active)awaiting=current?active:null;
 jump.hidden=!awaiting||awaiting===selected;
 jump.onclick=()=>{if(awaiting)select(awaiting)};
 root.hidden=!current;
 if(!current){root.replaceChildren();root.dataset.token='';return}
 if(root.dataset.token===current.token)return;
 const {token,who,command,cwd,reason,stage}=current,id=selected;
 root.dataset.token=token;
 const title=newEl('div','review-title'),avatar=newEl('b','avatar '+who);
 avatar.innerHTML=icon(who);
 title.append(avatar,newEl('strong','',names[who]+' 请求执行命令'),newEl('span','phase',stage));
 if(pending.length>1)title.append(newEl('small','',pending.length+' 条待确认'));
 const details=newEl('div','review-details');
 // Render only plain text. Make directional overrides and invisible controls explicit.
 const literal=s=>s.replace(/[\u0000-\u0008\u000b-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
 details.append(newEl('pre','',literal(command)),newEl('div','review-cwd','执行目录　'+literal(cwd)));
 if(reason&&reason!==command)details.append(newEl('div','review-reason','说明　'+literal(reason)));
 const buttons=newEl('div','review-actions');
 function decide(allow){
  if(id!==selected||id!==active||root.dataset.token!==token)return;
  for(const b of buttons.querySelectorAll('button'))b.disabled=true;
  send('approve',{id,token,allow})
 }
 const note=who==='codex'?'本次命令可能在沙盒外执行。':'仅对这条命令生效。';
 buttons.append(newEl('span','',note),action('拒绝',()=>decide(false)),action('仅允许这次',()=>decide(true),'confirm'));
 root.replaceChildren(title,details,buttons)
}
function drawLive(){
 drawApproval();
 const root=$('live');
 const rows=task?.status==='running'&&tab!=='wire'?(task.live?.rows||[]).filter(row=>
  tab==='talk'||['直接回答','综合交付','执行交付','修订交付','独立验收'].includes(row.stage)):[];
 const signature=JSON.stringify([task?.id,...rows.map(row=>[row.who,row.stage,row.time])]);
 if(root.dataset.key!==signature){
  root.dataset.key=signature;root.replaceChildren();
  for(const row of rows){
   const card=newEl('section','live-card'), title=newEl('div','live-title');
   const avatar=newEl('b','avatar '+row.who),clock=newEl('time');
   avatar.innerHTML=icon(row.who);clock.dataset.since=row.time;
   title.append(avatar,newEl('b','',names[row.who]),newEl('span','phase',row.stage),clock);
   card.append(title,newEl('div','live-status'),newEl('div','live-body'));
   root.append(card)
  }
 }
 root.hidden=!rows.length;
 rows.forEach((row,i)=>{
  const card=root.children[i],body=card.querySelector('.live-body');
  card.querySelector('.live-status').textContent=row.status+(row.truncated?' · 仅预览最近内容':'');
  const log=activityView(row,true);
  if(log&&log.parentElement!==card)card.insertBefore(log,body);
  if(body.source===row.text)return;
  const follow=body.scrollHeight-body.scrollTop-body.clientHeight<36, pos=body.scrollTop;
  body.source=row.text;body.hidden=!row.text;
  const text=newEl('div','text');
  if(row.text)renderMarkdown(text,row.text,task.id);
  body.replaceChildren(text);
  body.scrollTop=follow?body.scrollHeight:pos
 });
 liveClocks()
}
function draw(){
 if(draw.taskId!==task?.id){activityViews.clear();draw.taskId=task?.id}
 drawRows();const open=!!task, running=task?.status==='running';
 document.querySelector('main').classList.toggle('history',open);
 $('caption').textContent=task?.title||'新建任务';
 $('caption').title=$('caption').textContent;
 syncWindow();
 $('welcome').hidden=$('examples').hidden=open;
 $('ribbon').hidden=$('stream').hidden=$('logs').hidden=$('exportMD').hidden=!open;
 $('activity').hidden=!running;$('bottom').hidden=running||!!task?.sample;
 if($('bottom').hidden)toggleModels(false);
 $('sampleFooter').hidden=!task?.sample;
 $('sample').classList.toggle('selected',!!task?.sample);
 $('stop').hidden=active!==selected;
 $('progress').textContent=running?task.detail+' · '+modeNames[task.activeMode||task.mode]:'';
 showModels();inputs();if(!open){drawLive();return}
 for(const b of document.querySelectorAll('[data-tab]')){
  const chosen=b.dataset.tab===tab;
  b.classList.toggle('chosen',chosen);
  b.setAttribute('aria-selected',String(chosen));b.tabIndex=chosen?0:-1
 }
 $('stream').setAttribute('aria-labelledby','view-'+tab);
 const status=running&&task.participants?.length===1?'回答中':statusLabels[task.status];
 if($('state').textContent!==status)$('state').textContent=status;
 $('state').className=task.status;
 const box=$('stream'), root=$('messages');
 const stamp=[task.id,task.updated,task.status,tab,!!task.exchanges].join('/');
 if(stamp===renderStamp){drawLive();return}
 const follow=!renderStamp||box.scrollHeight-box.clientHeight-box.scrollTop<90;
 const pos=box.scrollTop;renderStamp=stamp;root.replaceChildren();
 let rows=task.messages;
 if(tab==='result'){
  const lastUser=rows.map(m=>m.who).lastIndexOf('user');
  rows=rows.slice(lastUser+1);
  const last=rows.map(m=>['直接回答','综合交付','执行交付','修订交付'].includes(m.stage)).lastIndexOf(true);
  rows=last<0?[]:rows.slice(last)
 }
 if(tab==='wire')rows=task.exchanges||[];
 drawLive();
 if(!rows.length&&$('live').hidden)root.append(newEl('p','empty',tab==='result'?'这一轮还没有交付内容。':'等待记录…'));
 for(const m of rows)root.append(entry(m,tab==='wire'));
 if(['attention','failed','stopped'].includes(task.status))root.append(newEl('div','warning',task.detail));
 box.scrollTop=follow&&tab!=='result'&&!task.sample?box.scrollHeight:pos;
}
window.receive=data=>{
 switch(data.type){
  case 'mobile':showPhone(data);break;
  case 'pickMobile':phoneAction('add',{paths:data.paths});break;
  case 'mobileActivity':send('poll',{id:selected,raw:tab==='wire'});break;
  case 'live':{
   if(selected!==data.id||task?.id!==data.id||task.status!=='running'||
      data.version!==task.updated||data.revision<=(task.live?.revision??-1))return;
   const box=$('stream'),follow=box.scrollHeight-box.clientHeight-box.scrollTop<90;
   for(const row of data.rows){
    if(row.activityId&&!row.steps)row.steps=task.live?.rows.find(prev=>prev.activityId===row.activityId)?.steps
   }
   task.live=data;drawLive();
   if(!$('live').hidden)$('messages').querySelector(':scope > .empty')?.remove();
   if(follow&&tab!=='wire'&&!$('live').querySelector('.activity-step[open]'))box.scrollTop=box.scrollHeight;
   break
  }
  case 'state':
   if(data.defaults)newTaskDefaults=data.defaults;
   if(data.removed){
    if(data.removed!==selected)return;
    submitting=false;table=data.rows;active=data.active;
    select(null);toast('当前任务记录已移除，已返回新建任务。');break;
   }
   if(!data.started&&(data.task?.id||null)!==selected)return;
   if(data.started){
    $('toast').hidden=true;
    drafts.delete(selected);
    if(!selected)drafts.set(null,{participants:participantDraft,executor:data.task.executor});
    participantDraft=null;modeDraft=null;scheduleDraft=null;executorDraft=null;$('shareHistory').checked=false;
    modelDraft=null;submitting=false;selected=data.task.id;folderDraft=null;folderOptions=[];files=[];$('task').value='';tab='talk';renderStamp='';
    folded.delete(rootsOf(data.task)[0]||'');
   }
   table=data.rows;active=data.active;awaiting=data.awaiting;task=data.task; draw();break;
  case 'health':
   states=data.agents;
   for(const [key,v] of Object.entries(states)){
   $(key).className='status '+v;$(key).textContent={ready:'已登录',login:'去登录',unavailable:'不可用'}[v];
   $(key).setAttribute('aria-label',names[key]+'，'+$(key).textContent+'，查看连接');
    if(v==='ready')send('models',{key});else catalogs[key]=[];
   }
   showModels();if(!verified){verified=true;send('verify')}break;
  case 'models':
   catalogs[data.key]=data.options;defaultEfforts[data.key]=data.defaultEfforts||[];
   showModels([data.key]);break;
  case 'filePreview':previewFile(data);break;
  case 'pickFolder':addFolders(data.paths);break;
  case 'pickFiles':files=[...new Set(files.concat(data.paths))];inputs();break;
  case 'copied':toast('已复制到剪贴板');break;
  case 'exportResult':
   $('exportMD').disabled=false;
   if(data.error)toast(data.error);
   else if(data.filename)toast('已导出「'+data.filename+'」');
   break;
  case 'error':submitting=false;showModels();inputs();toast(data.message);break;
 }
};
// AppKit menu commands and in-window controls share the same actions.
function syncWindow(){
 const title=$('caption').textContent, sidebar=!$('sidebar').hidden;
 const next=JSON.stringify([title,sidebar,!!task]);
 if(next===syncWindow.last)return;
 syncWindow.last=next;
 send('viewState',{title,sidebar,conversation:!!task})
}
function setSidebar(open){
 const button=$('sidebarToggle');
 $('sidebar').hidden=!open;$('quickNew').hidden=open;
 button.setAttribute('aria-expanded',String(open));
 button.title=open?'隐藏侧栏':'显示侧栏';
 button.setAttribute('aria-label',button.title);
 if(open)$('recent').before($('reviewJump'));else $('caption').after($('reviewJump'));
 resizeComposer();
 syncWindow()
}
function performCommand(command){
 if(!$('cover').hidden)return;
 switch(command){
  case 'sidebar':setSidebar($('sidebar').hidden);$('sidebarToggle').focus();break;
  case 'search':setSidebar(true);$('find').focus();$('find').select();break;
  case 'new':select(null);break;
  case 'logs':case 'exportMD':if(task)$(command).click();break;
  case 'help':help();break;
  case 'larger':case 'smaller':case 'actual':{
   const page=document.documentElement;
   const step=Number(page.dataset.textSize||0)+(command==='larger'?1:-1);
   page.dataset.textSize=String(command==='actual'?0:Math.min(4,Math.max(-1,step)));
   resizeComposer();
   break
  }
 }
}
window.performCommand=performCommand;
$('sidebarToggle').onclick=()=>performCommand('sidebar');
$('help').onclick=help;$('quickNew').onclick=$('new').onclick=()=>select(null);$('refresh').onclick=health;
$('exportMD').onclick=()=>{
 if(!task||task.id!==selected)return;
 $('exportMD').disabled=true;
 send('exportMarkdown',{id:task.id})
};
$('logs').onclick=logs;$('close').onclick=hide;$('cover').onclick=e=>{if(e.target===$('cover'))hide()};
$('grip').onmousedown=()=>send('drag');$('find').oninput=drawRows;
$('folder').onclick=()=>chosenFolders().length||folderOptions.length?projectFolders():send('pickFolder');$('attach').onclick=()=>send('pickFiles');
for(const b of document.querySelectorAll('[data-schedule]'))b.onclick=()=>{
 if(submitting||b.dataset.schedule===selectedSchedule())return;
 scheduleDraft=b.dataset.schedule;routing();inputs();
 if(task?.status==='running')toast('下轮将使用「'+scheduleNames[scheduleDraft]+'」，本轮执行方式不变。')
};
$('mode').onclick=()=>toggleAccess($('accessMenu').hidden);
for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>{
 modeDraft=b.dataset.mode;toggleAccess(false);inputs();$('mode').focus();
 if(task?.status==='running')toast('下轮将使用「'+modeNames[modeDraft]+'」，本轮权限不变。')
};
$('send').onclick=submit;$('task').oninput=inputs;
$('stop').onclick=()=>send('stop',{id:selected});
$('modelToggle').onclick=()=>toggleModels($('modelPanel').hidden);
$('modelDone').onclick=()=>{toggleModels(false);$('task').focus()};
$('shareHistory').onchange=inputs;
function closeModelsOutside(e){
 if(!$('accessMenu').hidden&&!$('permissions').contains(e.target))toggleAccess(false);
 if(!$('modelPanel').hidden&&!$('modelPanel').contains(e.target)&&!$('modelToggle').contains(e.target))toggleModels(false);
}
document.addEventListener('pointerdown',closeModelsOutside);
document.addEventListener('focusin',closeModelsOutside);
for(const key of agentKeys){
 $(key).onclick=()=>check(key);
 $(key+'Model').onchange=e=>{
  const model=e.target.value, info=modelInfo(key,model), previous=selectedSettings(key).effort;
  const preferred=model===newTaskDefaults?.[key]?.model?newTaskDefaults[key].effort:previous;
  const effort=info?.efforts?.includes(preferred)?preferred:info?.requiresEffort?info.efforts[0]:'';
  modelDraft={...modelDraft,[key]:{model,effort}};
  showModels([key]);
  if(previous&&previous!==effort)toast(names[key]+' 的思考强度已调整为“'+$(key+'Effort').selectedOptions[0].text+'”。');
 };
 $(key+'Effort').onchange=e=>{
  modelDraft={...modelDraft,[key]:{model:selectedSettings(key).model,effort:e.target.value}};
  showEffort(key);modelSummary();
 };
}
const tabs=[...document.querySelectorAll('[data-tab]')];
for(const b of tabs){
 b.onclick=()=>{tab=b.dataset.tab;renderStamp='';$('stream').scrollTop=0;if(tab==='wire')send('get',{id:selected,raw:true});else draw()};
 b.onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
  e.preventDefault();
  const index=e.key==='Home'?0:e.key==='End'?tabs.length-1:(tabs.indexOf(b)+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
  tabs[index].focus();tabs[index].click()
 }
}
const presets={review:'请独立审查所选项目的改动，互相核实疑点，再按严重程度列出问题、触发条件和修复建议。',compare:'请分别提出两种解决方案，互相挑战关键假设，再结合成本、风险与验证结果给出建议。\\n\\n需要解决的问题：',design:'请为所选项目设计一组最小回归测试，对比双方覆盖的边界条件，列出每项输入与预期结果。'};
const soloPresets={review:'请审查所选项目的改动，按严重程度列出问题、触发条件和修复建议。',compare:'请比较两种解决方案的成本与风险，给出建议和验证方法。\n\n需要解决的问题：',design:'请为所选项目设计一组最小回归测试，列出边界条件、输入和预期结果。'};
for(const b of document.querySelectorAll('[data-preset]'))b.onclick=()=>{
 const templates=participants().length===1?soloPresets:presets;
 $('task').value=templates[b.dataset.preset].replaceAll('\\n','\n');inputs();$('task').focus()
};
let composing=false;
$('task').addEventListener('compositionstart',()=>{composing=true});
$('task').addEventListener('compositionend',()=>{composing=false});
$('task').addEventListener('keydown',e=>{
 // WebKit can clear isComposing before sending the IME confirmation keystroke.
 if(e.key!=='Enter'||composing||e.isComposing||e.keyCode===229||e.defaultPrevented||
    e.shiftKey||e.altKey||e.ctrlKey||e.metaKey||!$('cover').hidden)return;
 e.preventDefault();
 if(!e.repeat&&!$('send').disabled)submit();
});
document.addEventListener('keydown',e=>{
 if(e.isComposing||e.defaultPrevented)return;
 if(!$('cover').hidden&&e.key==='Tab'){
  const controls=[...$('panel').querySelectorAll('button:enabled,input:enabled,[tabindex="0"]')].filter(b=>b.getClientRects().length);
  const edge=e.shiftKey?controls[0]:controls.at(-1);
  if(document.activeElement===edge){e.preventDefault();(e.shiftKey?controls.at(-1):controls[0]).focus()}
 }
 if(e.key==='Escape'){
  if(!$('accessMenu').hidden){toggleAccess(false);$('mode').focus()}
  else if(!$('modelPanel').hidden){toggleModels(false);$('modelToggle').focus()}
  else if(document.activeElement===$('find')&&!$('find').value)$('task').focus()
  else hide()
 }
 if(e.metaKey){
  const key=e.key.toLowerCase();
  const command=e.ctrlKey?(key==='s'?'sidebar':null):({n:'new',f:'search','+':'larger','=':'larger','-':'smaller','0':'actual'})[key];
  if(command){e.preventDefault();performCommand(command)}
 }
});
draw();send('get');health();
setInterval(()=>{
 if(task?.status==='running'&&task.live&&active===selected&&task.id===selected){
  send('live',{id:selected,version:task.updated,revision:task.live.revision,raw:tab==='wire'});
 }
},120);
setInterval(()=>{if(!$('live').hidden)liveClocks()},1000);
setInterval(()=>{if(!submitting)send('poll',{id:selected,raw:tab==='wire'})},1800);
