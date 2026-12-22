'use strict';

// Build a small, explicit set of DOM elements. Model output never supplies HTML,
// styles, attributes or WebKit bridge instructions.
const renderMarkdown = (()=>{
 const parser = window.markdownit?.({html:false,linkify:true,typographer:false});
 // markdown-it normally leaves file: links as literal Markdown. Let only local
 // paths reach our button renderer. Never navigate the WebView to a file URL.
 const localURL=/^file:\/\/(?:localhost)?\/(?![\/\\])/i;
 if(parser){
  const validate=parser.validateLink;
  parser.validateLink=href=>localURL.test(href)||validate(href);
 }
 // In Chinese prose, an opening quote or a closing parenthesis can touch
 // adjacent words without spaces. Adjust only actual emphasis delimiters,
 // leaving backslash escapes and fenced / inline code untouched.
 parser?.inline.ruler2.before('balance_pairs','cjk_strong',state=>{
  const han=/\p{Script=Han}/u;
  function adjust(delimiters){
   for(let i=0;i+1<delimiters.length;i++){
    const d=delimiters[i],next=delimiters[i+1];
    if(d.marker!==42||d.length!==2||next.token!==d.token+1||next.marker!==42)continue;
    const before=state.tokens[d.token-1]?.content.slice(-1)||'';
    const after=state.tokens[d.token+2]?.content[0]||'';
    if(han.test(before)&&/[“‘（「『【《]/.test(after)){
     d.open=next.open=true
    }else if(/[”’）」』】》。，！？：；]/.test(before)&&han.test(after)){
     d.close=next.close=true
    }
    i++
   }
  }
  adjust(state.delimiters);
  for(const meta of state.tokens_meta||[])if(meta?.delimiters)adjust(meta.delimiters);
 });
 const elements = new Set(['p','h1','h2','h3','h4','h5','h6','ul','ol','li','blockquote',
                           'strong','em','s','table','thead','tbody','tr','th','td']);

 function link(raw,uid,root){
  const href=(raw||'').trim();
  if(/^https?:\/\//i.test(href)){
   try{
    const url=new URL(href);
    if(!url.username&&!url.password){
     const el=newEl('a');el.href=url.href;el.title=url.href;el.rel='noreferrer noopener';
     return el
    }
   }catch{}
  }
  if(!href||/^(?:\/\/|\\)/.test(href))return newEl('span');
  if(href.startsWith('#')){
   let path;
   try{path=decodeURIComponent(href)}catch{return newEl('span')}
   const slug=s=>s.toLowerCase().trim().replace(/\s+/g,'-').replace(/[^\p{L}\p{N}_-]/gu,'');
   return action('',()=>{
    const target=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].find(h=>slug(h.textContent)===slug(path.slice(1)));
    if(target)target.scrollIntoView({block:'start'});
   },'md-link')
  }
  // Separate line references before decoding so %23 and %3F stay in filenames.
  const anchor=/#L([1-9]\d*)(?:-L?([1-9]\d*))?$/i.exec(href);
  let encoded=href.split(/[?#]/,1)[0];
  const suffix=/:([1-9]\d*)(?::\d+)?$/.exec(encoded);
  if(suffix)encoded=encoded.slice(0,suffix.index);
  if(localURL.test(encoded))encoded=encoded.replace(/^file:\/\/(?:localhost)?/i,'');
  else if(/^[a-z][\w+.-]*:/i.test(encoded))return newEl('span');
  let path;
  try{path=decodeURIComponent(encoded)}catch{return newEl('span')}
  if(!path||/^(?:\/\/|\\)/.test(path)||/[\x00-\x1f]/.test(path))return newEl('span');
  const start=Number(anchor?.[1]||suffix?.[1]),end=Number(anchor?.[2]||start);
  const range=Number.isSafeInteger(start)&&Number.isSafeInteger(end)&&end>=start;
  const el=action('',()=>range?send('previewFile',{id:uid,path,start,end}):send('revealFile',{id:uid,path}),'md-link md-file');
  const lines=start===end?String(start):start+'–'+end;
  el.title=range?path+' · 查看第 '+lines+' 行':'在 Finder 中显示 '+path;
  if(range)el.dataset.lines=lines;
  return el
 }

 function codeBlock(t){
  const info=t.info.trim().split(/\s+/)[0].slice(0,60);
  const lang=info.toLowerCase();
  const block=newEl('div','md-code'), bar=newEl('div','md-code-bar');
  const btn=action('',()=>copy(t.content),'md-copy');
  btn.innerHTML=icon('copy');btn.append('复制代码');
  bar.append(newEl('span','',info||'文本'),btn);
  const pre=newEl('pre'),code=newEl('code');
  // Skip highlighting huge blocks and never try to guess the language.
  if(lang&&t.content.length<=50000&&window.hljs?.getLanguage(lang)){
   try{
    const result=hljs.highlight(t.content,{language:lang,ignoreIllegals:true});
    const template=document.createElement('template');
    template.innerHTML=result.value;
    const fragment=template.content;
    if(fragment.textContent===t.content&&[...fragment.querySelectorAll('*')].every(
       el=>el.tagName==='SPAN'&&[...el.attributes].every(a=>a.name==='class'))){
     code.append(fragment)
    }
   }catch{ /* Plain code remains readable and copyable. */ }
  }
  if(!code.hasChildNodes())code.textContent=t.content;
  pre.append(code);block.append(bar,pre);
  return block
 }

 function render(root,tokens,uid,article=root){
  const stack=[root];
  for(const t of tokens){
   if(t.hidden)continue;
   const parent=stack[stack.length-1];
   if(t.type==='inline'){
    render(parent,t.children||[],uid,article);
   }else if(t.nesting===1){
    const el=t.type==='link_open'?link(t.attrGet('href'),uid,article):newEl(elements.has(t.tag)?t.tag:'span');
    if(t.tag==='ol'&&t.attrGet('start')!==null)el.start=Number(t.attrGet('start'));
    if(t.tag==='td'||t.tag==='th'){
     const align=/^text-align:(right|center|left)$/.exec(t.attrGet('style'));
     if(align)el.className='md-'+align[1];
    }
    if(t.tag==='table'){
     const box=newEl('div','md-table');box.append(el);parent.append(box)
    }else parent.append(el);
    stack.push(el)
   }else if(t.nesting===-1){
    if(t.type==='link_close'&&parent.dataset.lines&& !/(?:#L|:)\d+(?:[-–]L?\d+|:\d+)?$/i.test(parent.textContent)){
     parent.append(newEl('span','md-location',':'+parent.dataset.lines));
    }
    stack.pop()
   }else if(t.type==='fence'||t.type==='code_block'){
    parent.append(codeBlock(t))
   }else if(t.type==='code_inline'){
    parent.append(newEl('code','',t.content))
   }else if(t.type==='hardbreak'||t.type==='softbreak'){
    parent.append(newEl('br'))
   }else if(t.type==='hr'){
    parent.append(newEl('hr'))
   }else if(t.type==='image'){
    // A response must not initiate a network request just by being displayed.
    const imageLink=link(t.attrGet('src'),uid,article);
    imageLink.textContent=t.content||'查看图片';parent.append(imageLink)
   }else{
    let text=t.content;
    const li=parent.tagName==='LI'?parent:parent.tagName==='P'&&parent.parentElement?.tagName==='LI'?parent.parentElement:null;
    const task=li&&!parent.firstChild&&(li===parent||li.firstChild===parent)&&/^\[([ xX])\](?:\s+|$)/.exec(text);
    if(task){
     li.classList.add('md-task');
     const done=task[1]!==' ',box=newEl('span','md-check'+(done?' checked':''),done?'✓':'');
     box.setAttribute('role','checkbox');box.setAttribute('aria-checked',String(done));
     box.setAttribute('aria-disabled','true');parent.append(box);
     text=text.slice(task[0].length)
    }
    parent.append(document.createTextNode(text))
   }
  }
 }

 return (el,source,uid)=>{
  try{
   render(el,parser.parse(source,{}),uid);
   el.classList.add('markdown');
  }catch{
   el.textContent=source
  }
 };
})();
