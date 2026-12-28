'use strict';
const $=id=>document.getElementById(id);
const names={...DuoRoles.names,user:'你'};
const modes={discuss:'只读分析',edit:'项目内编辑',full:'完全访问'};
const statusNames={running:'执行中',done:'已完成',stopped:'已停止',failed:'未完成',attention:'待确认'};
const glyphs={
 back:'m15 5-7 7 7 7',down:'m6 9 6 6 6-6',plus:'M5 12h14M12 5v14',close:'m6 6 12 12M6 18 18 6',
 search:'M20 20l-5-5M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0',
 copy:'M9 9h11v11H9zM15 6V4H4v11h2',arrow:'M12 20V4M5 11l7-7 7 7',
 ...DuoRoles.paths,
 sliders:'M4 7h6m4 0h6M4 17h3m4 0h9M14 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0'
};
function icon(key){
 return `<svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round" stroke-linecap="round"><path d="${glyphs[key]}"/></svg>`
}
document.querySelectorAll('[data-icon]').forEach(node=>node.innerHTML=icon(node.dataset.icon));
function newEl(tag,cls,text){
 const node=document.createElement(tag);
 if(cls)node.className=cls;
 if(text!=null)node.textContent=text;
 return node
}
function action(label,cb,cls='secondary'){
 const b=newEl('button',cls,label);b.onclick=cb;return b
}
function badge(who){
 const b=newEl('b','badge '+who);b.innerHTML=icon(who);return b
}
let noticeTimer;
function toast(message){
 $('notice').textContent=message;$('notice').hidden=false;
 clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('notice').hidden=true,3800)
}
function send(){toast('请在 Mac 上打开本地文件。')}
async function copy(text){
 try{
  if(navigator.clipboard)await navigator.clipboard.writeText(text);
  else{
   const area=newEl('textarea');area.value=text;document.body.append(area);area.select();
   try{if(!document.execCommand('copy'))throw new Error()}finally{area.remove()}
  }
  toast('已复制')
 }catch{toast('请长按文字复制')}
}
function sheet(title){
 $('sheetTitle').textContent=title;
 const box=$('sheetContent');box.replaceChildren();
 if(!$('sheet').open)$('sheet').showModal();
 $('sheet').scrollTop=0;
 return box
}
const closeSheet=()=>$('sheet').close();
$('close').onclick=closeSheet;
function choice(title,desc,selected,fn){
 const b=action(title,fn,'choice');b.append(newEl('small','',desc));
 b.setAttribute('aria-pressed',String(selected));return b
}
const shortPath=path=>path?.split('/').pop()||path||'无项目';
const header=document.querySelector('header');
let state=null,selected=null,task=null,settings=null,tab='talk',timer,generation=0,busy=false;
let historyKey='',liveKey='',online=false,settingsBase='';
const drafts=new Map();
function unpair(message){
 generation++;clearTimeout(timer);drafts.clear();closeSheet();
 state=task=settings=selected=null;historyKey=liveKey='';online=false;
 for(const id of ['chat','home','running','offline','notice'])$(id).hidden=true;
 for(const id of ['messages','history','live','sheetContent','workspace','detail'])$(id).replaceChildren();
 $('input').value=$('query').value='';
 $('title').textContent='AgentDuo';$('host').querySelector('span').textContent='';
 header.hidden=true;$('pair').hidden=false;$('pairError').textContent=message;
 if(location.hash)history.replaceState(null,'','/');
 timer=setTimeout(poll,4000)
}
async function api(op,data={}){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
 try{
  const response=await fetch('/api/'+op,{method:'POST',credentials:'omit',signal:controller.signal,
   headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const result=await response.json();
  if([401,403].includes(response.status))unpair(result.error);
  if(!response.ok)throw new Error(result.error||'Mac 暂时无法处理请求。');
  return result
 }catch(e){
  if(e.name==='AbortError'||e instanceof TypeError)throw new Error('无法连接 Mac，请检查 Tailscale 和 AgentDuo。');
  throw e
 }finally{clearTimeout(timeout)}
}
function devices(){
 const box=sheet('切换 Mac');
 box.append(choice(state.name,'当前 Mac · '+location.host,true,closeSheet));
 for(const mac of state.macs){
  const link=newEl('a','choice',mac.name);
  link.href=mac.url;link.target='_blank';link.rel='noreferrer noopener';
  link.append(newEl('small','',mac.online?'打开另一台 Mac，需在该设备上允许连接':'Tailscale 显示离线'));box.append(link)
 }
 box.append(newEl('p','','每台 Mac 分别开启「连接手机」。切换设备或关闭页面不会停止任务。'),
  action('撤销这台手机的授权',async()=>{
   try{await api('logout');unpair('已撤销本机授权。')}catch(e){closeSheet();toast(e.message)}
  },'wide danger'))
}
$('host').onclick=devices;
function drawHistory(){
 const query=$('query').value.trim().toLowerCase();
 const key=JSON.stringify([query,state.rows,state.active,state.awaiting]);
 if(historyKey===key)return;
 historyKey=key;
 const root=$('history'),groups=new Map();
 root.replaceChildren();
 const today=new Date();today.setHours(0,0,0,0);
 for(const row of state.rows){
  if(![row.title,...row.folders].join(' ').toLowerCase().includes(query))continue;
  const date=new Date(row.updated*1000),recent=date>=today;
  const group=row.id===state.active?'当前任务':recent?'今天':'更早';
  if(!groups.has(group))groups.set(group,newEl('div','group'));
  const button=action('',()=>openChat(row.id),'row '+row.status);
  const info=newEl('span');
  const status=row.id===state.active&&state.awaiting?'等待审批':statusNames[row.status];
  info.append(newEl('strong','',row.title),newEl('small','',shortPath(row.folders[0])+' · '+status));
  const dateText=date.toLocaleString('zh-CN',recent?{hour:'2-digit',minute:'2-digit'}:{month:'numeric',day:'numeric'});
  button.append(badge(row.chair),info,newEl('time','',dateText));groups.get(group).append(button)
 }
 for(const [label,group] of groups)root.append(newEl('div','section',label),group);
 if(!groups.size)root.append(newEl('p','empty',query?'没有匹配的会话':'还没有会话，点「新建任务」开始。'))
}
$('query').oninput=drawHistory;
const availableAgents=()=>Object.keys(DuoRoles.names).filter(k=>Object.hasOwn(state.defaults,k));
function defaults(){
 const all=availableAgents(),ready=all.filter(k=>state.health[k]==='ready');
 const first=ready[0]||all[0],pair=!task&&ready.length>1;
 const settings={chair:task?.chair||first,participants:task?.participants?.slice()||(pair?ready:[task?.chair||first]),
  mode:task?.mode||(pair?'full':'discuss'),schedule:task?.schedule||(pair?'review':'serial'),folders:task?.folders.slice()||[],models:{},efforts:{}};
 if(DuoRoles.review(settings))settings.executor=task?.executor||first;
 for(const k of all){
  const def=state.defaults[k],catalog=state.catalogs[k];
  const useDefault=!catalog||!!catalog[def.model];
  settings.models[k]=task?.models?.[k]??(useDefault?def.model:'');
  const row=catalog?.[settings.models[k]];
  const effort=useDefault?def.effort:'';
  settings.efforts[k]=task?.efforts?.[k]??(!row||row.efforts?.includes(effort)?effort:row.requiresEffort?row.efforts[0]:'')
 }
 return settings
}
function currentDraft(){
 if(!settings)return null;
 const text=$('input').value;
 if(!text&&JSON.stringify(settings)===settingsBase)return null;
 return {text,settings,version:task?.updated,base:settingsBase}
}
function syncSettings(draft){
 settings=defaults();
 settingsBase=JSON.stringify(settings);
 if(!draft)return;
 if(draft.version===task?.updated||draft.base===settingsBase){
  settings=draft.settings
 }else{
  // Keep unsent text, but never send it with a newly elevated permission.
  const levels=['discuss','edit','full'];
  if(draft.text&&levels.indexOf(settings.mode)>levels.indexOf(draft.settings.mode))settings.mode='discuss';
  if($('sheet').open)closeSheet();
  toast('Mac 已更新会话，请核对项目和权限后再发送。')
 }
 if(task?.folders.length)settings.folders=task.folders.slice()
}
function navigate(id){
 if(settings){
  const draft=currentDraft();
  if(draft)drafts.set(selected,draft);else drafts.delete(selected)
 }
 selected=id;task=settings=null;liveKey='';tab='talk';closeSheet();
 $('input').value=drafts.get(id)?.text||'';resizeInput();
 $('messages').replaceChildren();$('live').replaceChildren();$('detail').textContent='';
 $('chat').hidden=id===null;$('home').hidden=id!==null;
 $('review').hidden=$('executing').hidden=$('composer').hidden=true;
 $('welcome').hidden=id!=='';$('tabs').hidden=!id;
 $('title').textContent=id?'读取会话…':id===''?'新建任务':'AgentDuo';
 $('back').hidden=id===null;$('logo').hidden=id!==null;
 $('stream').scrollTop=0;poll()
}
function openChat(id){
 if(busy)return;
 if(selected===null)history.pushState({chat:true},'','#chat');
 navigate(id)
}
function back(){
 if(history.state?.chat)history.back();else navigate(null)
}
window.onpopstate=()=>{if(state)navigate(null)};
$('back').onclick=back;$('create').onclick=()=>openChat('');
$('running').onclick=()=>{if(state.active)openChat(state.active)};
function renderMessage(m,live=false){
 const node=newEl('article',m.who==='user'?'user':'');
 const text=newEl('div','text');
 if(m.who==='user'||live)text.textContent=m.text;
 else renderMarkdown(text,m.text,selected);
 if(m.who==='user'&&m.executor)node.append(newEl('small','',DuoRoles.describe(m,names)));
 if(m.who!=='user'){
  const meta=newEl('div','meta');
  meta.append(badge(m.who),newEl('strong','',names[m.who]),newEl('small','',m.stage+(live?' · '+m.status:'')));
  if(!live){
   const b=action('',()=>copy(m.text),'');b.innerHTML=icon('copy');b.setAttribute('aria-label','复制回复');
   meta.append(b)
  }
  node.append(meta)
 }
 node.append(text);
 if(m.notice)node.append(newEl('p','warn',m.notice));
 return node
}
function drawMessages(){
 const root=$('messages');root.replaceChildren();
 $('talk').setAttribute('aria-pressed',String(tab==='talk'));
 $('result').setAttribute('aria-pressed',String(tab==='result'));
 $('live').hidden=tab==='result';
 if(!task)return;
 if(tab==='result'){
  const rows=task.messages.slice(task.messages.map(m=>m.who).lastIndexOf('user')+1);
  const last=rows.map(m=>['直接回答','综合交付','执行交付','修订交付'].includes(m.stage)).lastIndexOf(true);
  if(last<0)root.append(newEl('p','empty','本轮还没有交付结果。'));
  else for(const message of rows.slice(last))root.append(renderMessage(message))
 }else for(const m of task.messages)root.append(renderMessage(m));
 $('detail').textContent=task.detail;
 $('title').textContent=task.title
}
for(const key of ['talk','result'])$(key).onclick=()=>{
 tab=key;drawMessages();$('stream').scrollTop=key==='talk'?$('stream').scrollHeight:0
};
function controls(){
 const here=!!selected&&state.active===selected;
 $('running').hidden=!state.active||here;
 $('running').textContent=state.awaiting?'有命令待审批，前往查看 ›':'Mac 正在执行任务，前往查看 ›';
 $('review').hidden=!here||!state.live?.approvals.length;
 $('review').textContent='查看待审批命令（'+(state.live?.approvals.length||0)+'）';
 $('executing').hidden=!here;
 $('executing').querySelector('span').textContent=state.live?.rows[0]?.status||'正在执行';
 $('composer').hidden=here||!settings;
 if(!settings)return;
 const both=settings.participants.length>1;
 $('options').querySelector('span').textContent=DuoRoles.review(settings)?names[settings.executor]+' 执行':both?'双方协作':names[settings.participants[0]];
 $('welcome').querySelector('p').textContent=DuoRoles.review(settings)?DuoRoles.describe(settings,names)+'。':'任务会在 Mac 上执行，离开页面也会继续。';
 $('mode').textContent=modes[settings.mode];$('mode').classList.toggle('full',settings.mode==='full');
 $('workspace').textContent=shortPath(settings.folders[0]);
 $('project').textContent=settings.folders.length?shortPath(settings.folders[0])+' · 更换项目':'选择 Mac 上的项目';
 $('submit').disabled=!online||busy||!!state.active||!$('input').value.trim()||task?.status==='running'
}
function resizeInput(){
 const input=$('input');input.style.height='auto';
 if(input.scrollHeight)input.style.height=Math.min(input.scrollHeight,160)+'px'
}
$('input').oninput=()=>{resizeInput();controls()};
async function poll(){
 clearTimeout(timer);
 if(document.hidden)return;
 const current=++generation;
 try{
  const next=await api('state',{id:selected,version:task?.updated});
  if(current!==generation)return;
  if(next.removed){toast('会话已被移除。');return navigate(null)}
  state=next;online=true;header.hidden=false;$('pair').hidden=true;$('offline').hidden=true;document.body.classList.remove('disconnected');
  $('host').querySelector('span').textContent=state.name;
  if(selected===null){
   $('home').hidden=false;$('back').hidden=true;drawHistory()
  }else{
   const stream=$('stream'),follow=!task||stream.scrollHeight-stream.scrollTop-stream.clientHeight<100;
   if(next.task||!settings){
    const draft=settings?currentDraft():drafts.get(selected);
    if(next.task){task=next.task;drawMessages()}
    syncSettings(draft);
    drafts.delete(selected)
   }
   const stamp=state.live?JSON.stringify([state.run,state.live.revision]):'';
   const liveChanged=stamp!==liveKey;
   if(liveChanged){
    liveKey=stamp;$('live').replaceChildren(...(state.live?.rows||[]).map(row=>renderMessage(row,true)))
   }
   controls();
   if((next.task||liveChanged)&&follow&&tab==='talk')stream.scrollTop=stream.scrollHeight
  }
  if(selected===null)controls()
 }catch(e){
  if(current!==generation)return;
  if(!state)return unpair(e.message);
  online=false;$('offline').hidden=false;document.body.classList.add('disconnected');$('submit').disabled=true
 }finally{
  if(current===generation&&!document.hidden)timer=setTimeout(poll,online&&state?.active?1100:4000)
 }
}
$('offline').onclick=$('retry').onclick=poll;
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
window.addEventListener('online',poll);

function option(parent,label,items,value,onChange){
 const wrap=newEl('label','option'),select=newEl('select');
 for(const [v,name] of items)select.add(new Option(name,v));
 select.value=value;select.onchange=()=>onChange(select.value);
 wrap.append(newEl('span','',label),select);parent.append(wrap)
}
function showOptions(){
 const box=sheet('任务设置'),s=settings;
 const current=s.folders[0]||'';
 if(task?.folders.length){
  box.append(newEl('p','','项目 · '+task.folders.join('、')))
 }else{
  option(box,'项目',[['','无项目'],...state.projects.map(p=>[p,shortPath(p)])],current,v=>{
   s.folders=v?[v]:[];showOptions()
  });
  box.append(newEl('p','',current||'可在 Mac 的「连接手机」中添加其他项目。'))
 }
 const review=DuoRoles.review(s),multi=s.participants.length>1;
 box.append(newEl('p','role-help',!multi?'点图标选择参与者':review?'点图标选人，点角色切换执行人':task?'点图标选人，原主持人保持不变':'点图标选人，点角色切换主持人'));
 const members=newEl('div');box.append(members);
 DuoRoles.picker(members,{all:availableAgents(),names,icon,settings:s,locked:!!task,disabled:busy,onChange:change=>{
  Object.assign(s,change);
  if(!task)s.chair=s.executor;
  showOptions()
 }});
 if(multi){
  const strip=newEl('div','duo-schedules');
  strip.setAttribute('role','group');strip.setAttribute('aria-label','执行方式');
  for(const [key,name] of [['review','指定执行人'],['parallel','并行'],['serial','串行']]){
   const b=action(name,()=>{
    s.schedule=key;
    if(key==='review'&&!s.participants.includes(s.executor))s.executor=s.participants[0];
    showOptions()
   },'');
   b.dataset.schedule=key;b.disabled=s.participants.length>2&&key!=='review';
   b.setAttribute('aria-pressed',String(s.schedule===key));strip.append(b)
  }
  box.append(strip);
  box.append(newEl('p','role-help',review?DuoRoles.describe(s,names)+'。':
    s.mode==='full'?'完全访问下双方均可写入。':'双方独立提案，主持人综合交付。'))
 }
 for(const k of s.participants){
  const catalog=state.catalogs[k]||{},model=s.models[k],effort=s.efforts[k];
  const models=[['','跟随 CLI'],...Object.values(catalog).filter(row=>row.id).map(row=>[row.id,row.name])];
  if(model&&!Object.hasOwn(catalog,model))models.push([model,model]);
  option(box,names[k],models,model,v=>{
   s.models[k]=v;s.efforts[k]=catalog[v]?.requiresEffort?catalog[v].efforts[0]:'';showOptions()
  });
  const levels=[...(catalog[model]?.efforts||[])];
  if(effort&&!levels.includes(effort))levels.push(effort);
  if(levels.length){
   const items=levels.map(l=>[l,({low:'低',medium:'中',high:'高',xhigh:'极高'})[l]||l]);
   if(!catalog[model]?.requiresEffort)items.unshift(['','默认']);
   option(box,'思考强度',items,effort,v=>s.efforts[k]=v)
  }
  if(['login','unavailable'].includes(state.health[k]))box.append(newEl('p','warn',names[k]+' 暂不可用，请在 Mac 上检查登录。'))
 }
 box.append(action('完成',closeSheet,'primary wide'));
 controls()
}
$('sheet').onclose=()=>{if(state)controls()};
$('options').onclick=$('project').onclick=showOptions;
$('mode').onclick=()=>{
 const box=sheet('工作权限');
 const desc={discuss:'分析和回答问题，不修改项目。',edit:'主持人可修改项目。额外命令权限可在手机或 Mac 上逐次审批。',
  full:'所有参与者都可在沙盒外执行命令、联网和修改项目外的文件，无需逐次审批。'};
 if(DuoRoles.review(settings)){
  desc.edit='仅 '+names[settings.executor]+' 可编辑项目。额外命令权限可在手机或 Mac 上逐次审批。';
  desc.full='仅 '+names[settings.executor]+' 可在沙盒外执行命令、联网和按要求部署，命令免审批。其他参与者只读复核。'
 }
 for(const [mode,label] of Object.entries(modes)){
  box.append(choice(label,desc[mode],settings.mode===mode,()=>{
   settings.mode=mode;closeSheet();controls();
   if(mode==='edit'&&!settings.folders.length)showOptions()
  }))
 }
};
async function submit(request){
 if(busy||!online||selected===null||state.active||request.id!==(selected||null)||request.version!==task?.updated){
  toast('会话已变化，请检查后重新发送。');return
 }
 busy=true;controls();
 try{
  const result=await api('start',request);
  drafts.delete(request.id||'');
  if(selected!==null&&(selected||null)===request.id){settings=null;navigate(result.id)}
  else poll()
 }catch(e){toast(e.message);poll()}finally{busy=false;if(state)controls()}
}
$('submit').onclick=()=>{
 const s=settings;
 if(!s||!$('input').value.trim()||$('submit').disabled)return;
 if(s.mode==='edit'&&!s.folders.length)return showOptions();
 if(s.mode==='edit'&&!DuoRoles.review(s)&&!s.participants.includes(s.chair))return toast('项目内编辑需要主持人 '+names[s.chair]+' 参与。');
 for(const k of s.participants){
  if(['login','unavailable'].includes(state.health[k]))return toast('请先在 Mac 上连接 '+names[k]+'。')
 }
 const request={...s,schedule:s.participants.length===1?'serial':s.schedule,id:selected||null,body:$('input').value,version:task?.updated};
 if(!DuoRoles.review(request))delete request.executor;
 const writers=DuoRoles.writers(request);
 if(s.mode!=='full'||(task?.mode==='full'&&writers.every(k=>task.fullAccessAgents?.includes(k))))return submit(request);
 const box=sheet('为本次对话开启完全访问？');
 box.append(newEl('p','',writers.map(k=>names[k]).join(' 和 ')+' 将在 '+state.name+' 上获得完全访问权限。'+
  (DuoRoles.review(s)?'可按要求部署。'+DuoRoles.others(s).map(k=>names[k]).join('、')+' 只读复核，不能写入或部署。':'')),
  newEl('p','warn','可在沙盒外执行命令、联网，读取、修改或删除项目外的文件。命令不会逐条询问，操作可能无法撤销。'),
  newEl('p','','授权仅在本对话有效。以其他权限发送后会清除授权。新增完全访问者时需要再次确认。'));
 if(s.schedule==='parallel'&&s.participants.length===2)box.append(newEl('p','warn','并行时双方都有写权限，修改文件建议选串行。'));
 box.append(action('开启并发送',()=>{closeSheet();submit({...request,confirmFull:true})},'danger wide'),
  action('取消',closeSheet,'secondary wide'))
};
async function decide(op,data){
 if(busy)return;
 busy=true;closeSheet();
 try{await api(op,data);toast(op==='stop'?'已请求停止':data.allow?'已允许本次命令':'已拒绝本次命令')}
 catch(e){toast(e.message)}
 finally{busy=false;poll()}
}
$('stop').onclick=()=>{
 const request={id:selected,run:state.run};
 const box=sheet('停止当前任务？');
 box.append(newEl('p','','已经写入的文件会保留。'),
  action('确认停止',()=>decide('stop',request),'danger wide'),action('继续运行',closeSheet,'secondary wide'))
};
const visibleText=value=>value.replace(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/gu,
 ch=>'\\u'+ch.charCodeAt(0).toString(16).padStart(4,'0'));
$('review').onclick=()=>{
 const box=sheet('审批命令');
 for(const item of state.live.approvals){
  const request={id:selected,run:state.run,token:item.token};
  box.append(newEl('p','',names[item.who]+' · '+item.stage),
   newEl('p','',visibleText(item.reason||'请求额外命令权限')),
   newEl('pre','command',visibleText(item.command)),
   newEl('p','','工作目录 · '+visibleText(item.cwd)),
   action('仅允许这一次',()=>decide('approve',{...request,allow:true}),'primary wide'),
   action('拒绝',()=>decide('approve',{...request,allow:false}),'danger wide'))
 }
};
if(location.hash)history.replaceState(null,'','/');
$('pair').hidden=false;
poll();
