'use strict';
// The caller owns the draft. Changing a role never carries an access grant with it.
const DuoRoles=(()=>{
 // One entry supplies the name and icon to both pickers.
 const agents={
  codex:{name:'Codex',path:'m6 7 5 5-5 5m7 0h5'},
  agy:{name:'Antigravity',path:'M3 17 Q6 17 9 9 C11 4 13 4 15 9 Q18 17 21 17'}
 };
 const names=Object.fromEntries(Object.entries(agents).map(([key,row])=>[key,row.name]));
 const paths=Object.fromEntries(Object.entries(agents).map(([key,row])=>[key,row.path]));
 const review=s=>s.participants.length>1&&s.schedule==='review';
 const writers=s=>review(s)?[s.executor]:s.participants;
 const others=s=>s.participants.filter(k=>k!==s.executor);
 function describe(s,names){
  return names[s.executor]+' 执行，'+others(s).map(k=>names[k]).join('、')+' 只读复核'
 }
 function toggle(s,all,key){
  const active=s.participants.includes(key);
  if(active&&s.participants.length===1)return;
  const participants=all.filter(k=>k===key?!active:s.participants.includes(k));
  const executor=participants.includes(s.executor)?s.executor:participants[0];
  const schedule=s.participants.length===1||participants.length>2?'review':s.schedule;
  return {participants,executor,schedule}
 }
 function picker(root,{all,names,icon,settings:s,locked,disabled,onChange}){
  const current=document.activeElement;
  const ref=root.contains(current)?current.dataset.member||current.dataset.assign:null;
  const assign=current?.hasAttribute('data-assign');
  root.classList.add('duo-members');
  root.setAttribute('role','group');root.setAttribute('aria-label','本轮参与者');
  root.replaceChildren();
  const solo=s.participants.length===1, fixed=review(s);
  const lead=fixed?s.executor:s.chair;
  for(const k of all){
   const active=s.participants.includes(k),last=active&&solo;
   const item=document.createElement('div');
   item.className='duo-member';item.dataset.active=String(active);
   const pick=document.createElement('button');
   pick.type='button';pick.dataset.member=k;pick.disabled=disabled;
   pick.setAttribute('aria-pressed',String(active));pick.setAttribute('aria-disabled',String(last||disabled));
   pick.title=last?'至少保留一位参与者':(active?'取消选择 ':'选择 ')+names[k];
   pick.setAttribute('aria-label',names[k]+(last?'，至少保留一位参与者':''));
   const mark=document.createElement('b');
   mark.className='duo-symbol';mark.setAttribute('aria-hidden','true');
   mark.innerHTML=icon(k);
   const caption=document.createElement('span');caption.textContent=names[k];
   pick.append(mark,caption);
   pick.onclick=()=>{const change=toggle(s,all,k);if(change)onChange(change)};
   item.append(pick);
   if(active&&!solo){
    const role=document.createElement('button');
    role.type='button';role.dataset.assign=k;role.disabled=disabled;
    const chosen=k===lead,canChange=!chosen&&(fixed||!locked);
    const label=fixed?'执行人':'主持人';
    role.textContent=chosen?label:fixed?'只读评审':'参与者';
    role.setAttribute('aria-pressed',String(chosen));
    role.setAttribute('aria-disabled',String(!canChange||disabled));
    role.title=canChange?'将 '+names[k]+' 设为'+label:names[k]+' · '+role.textContent;
    role.setAttribute('aria-label',role.title);
    role.onclick=()=>{if(canChange)onChange({executor:k})};
    item.append(role)
   }else{
    const detail=document.createElement('small');detail.textContent=active?'单聊':'未选中';
    item.append(detail)
   }
   root.append(item)
  }
  if(ref){
   const buttons=Array.from(root.querySelectorAll('button'));
   buttons.find(b=>b.dataset[assign?'assign':'member']===ref)?.focus({preventScroll:true})
  }
 }
 return {names,paths,review,writers,others,describe,picker}
})();
