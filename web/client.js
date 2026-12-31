'use strict';
const $ = s => document.querySelector(s);
const paths = {
  panel:'M4 3h16q1 0 1 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 1-2 M9 3v18',
  plus:'M5 12h14M12 5v14', close:'M6 6l12 12M18 6 6 18',
  chat:'M8 20 3 22l1.5-6a9 9 0 1 1 3.5 4M8 10h8m-8 4h5',
  bars:'M4 20V10m8 10V4m8 16v-7',
  moon:'M20.9 13A9 9 0 0 1 11 3a9.1 9.1 0 1 0 9.9 10Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  calendar:'M3 6h18v15H3zM3 11h18M7 3v5m10-5v5',
  shuffle:'M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3m-3-3 3 3-3 3',
  edit:'m4 16 12-12 4 4L8 20l-5 1zM14 6l4 4',
  down:'m6 9 6 6 6-6',
  back:'M20 12H4m7-7-7 7 7 7',
  search:'M17 17l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21q1-6 8-6t8 6',
  settings:'M3 7h5m4 0h9M3 17h10m4 0h4M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  clip:'M20 11 11 20a6 6 0 0 1-8-9l9-9a4 4 0 0 1 6 6l-9 9a2 2 0 0 1-3-3l8-8',
  send:'M12 19V5m-7 7 7-7 7 7', arrow:'M6 18 18 6M7 6h11v11',
  cap:'m2 9 10-5 10 5-10 5zM6 12v5q6 5 12 0v-5M22 9v7',
  brief:'M4 7h16q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2M8 7V5q0-2 2-2h4q2 0 2 2v2M2 12q10 5 20 0M12 13v3',
  doc:'M5 3h10l5 5v13H5zM14 3v6h6M9 13h7m-7 4h5',
  cost:'M10 3a9 9 0 1 0 11 11H10zM14 2v8h8a9 9 0 0 0-8-8Z',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  ticks:'m2 12 5 5L18 6M12 16l2 2 9-10',copy:'M8 8h12v13H8zM4 15V3h12',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  happy:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M8 10v.4m8-.4v.4M8 14q4 5 8 0',
  neutral:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M8 10v.4m8-.4v.4M8 15h8',
  sad:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M8 10v.4m8-.4v.4M8 17q4-5 8 0'
};
function icon(id) {return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[id]+'"/></svg>'}
document.querySelectorAll('[data-i]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.i)));
const escapeHTML = s => String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const h=escapeHTML, num=n=>n.toLocaleString('en-US'), usd=n=>'$'+(n?n.toFixed(9).replace(/0+$/,''):'0.00');
const labels=['Happy','Neutral','Not happy'], faces=['happy','neutral','sad'];
const message=$('#message'), stream=$('#stream'), dialog=$('dialog');
const kb='https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/edit?usp=sharing';
let state={chats:[]}, active='', turns=[], busy=false, section='chat', file=null, review=false, nextReview=false, timer, admin=null;
const link=(url,title)=>'<a target="_blank" rel="noopener noreferrer" href="'+h(url)+'">'+h(title)+icon('arrow')+'</a>';
const time=t=>new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
const date=t=>new Date(t*1000).toLocaleDateString([],{month:'short',day:'numeric',year:'numeric'});
const sum=(items,k)=>items.reduce((s,i)=>s+(i[k]||0),0);
const tokens=x=>x.input+x.output;
function notify(s){$('#toast').hidden=false;$('#toast').textContent=s;clearTimeout(timer);timer=setTimeout(()=>$('#toast').hidden=true,5000)}
async function api(path, options={}){
  const r=await fetch('/api/'+path,{...options,headers:{'X-Alumnx':'1',...options.headers}});
  if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'Connection failed. Try again.');
  return r.json();
}
function modal(title,html){$('h2').textContent=title;$('#contents').innerHTML=html;dialog.showModal()}
$('#close').onclick=()=>dialog.close();
function sidebar(open) {
  document.body.classList.toggle('fold',!open);
  $('#scrim').hidden=!open || innerWidth>760;
  $('main').inert=open&&innerWidth<=760;
  $('#menu').ariaExpanded=String(open);
}
$('#menu').onclick=()=>{sidebar(true);$('#collapse').focus()};
$('#collapse').onclick=$('#scrim').onclick=()=>{sidebar(false);$('#menu').focus()};
const compact=()=>{if(innerWidth<=760) sidebar(false)};
let narrow=innerWidth<=760;
compact();
window.addEventListener('resize',()=>{
  const small=innerWidth<=760;
  if(small!==narrow)sidebar(!small);
  narrow=small;
  resize();
  updateJump();
});
const footer=$('footer');
const drafts=new Map(); // Keep unsent text only in this tab's memory.
let pendingChat=0;
function setTheme(dark){
  document.body.classList.toggle('dark',dark);
  $('meta[name="theme-color"]').content=dark?'#1d1e1b':'#fcfbf8';
  const b=$('#theme');
  b.innerHTML=icon(dark?'sun':'moon');
  b.title=b.ariaLabel=dark?'Use light mode':'Use dark mode';
}
setTheme(localStorage.getItem('appearance')!=='light');
$('#theme').onclick=()=>{
  const dark=!document.body.classList.contains('dark');
  setTheme(dark);
  localStorage.setItem('appearance',dark?'dark':'light');
};
function toggleSearch(){
  const s=$('#search');
  s.hidden=!s.hidden;
  $('#filter').ariaExpanded=String(!s.hidden);
  s.value='';
  historyList();
  if(!s.hidden)s.focus();
  else $('#filter').focus();
}
$('#filter').onclick=toggleSearch;
$('#search').oninput=historyList;
document.addEventListener('keydown',e=>{
  if(dialog.open)return;
  if(e.altKey&&e.key.toLowerCase()==='n'){
    e.preventDefault();
    $('#new').click();
  }
  if(e.key==='Escape'){
    if(!$('#search').hidden)toggleSearch();
    else compact();
  }
});
function historyList(){
  const list=state.chats.filter(x=>x.title.toLowerCase().includes($('#search').value.toLowerCase()));
  $('#history').innerHTML=list.map(x=>'<div class="thread '+(active===x.id&&section==='chat'?'selected':'')+'"><button data-chat="'+x.id+'" title="'+h(x.title)+'">'+icon('chat')+'<span>'+h(x.title)+'</span></button><button class="icon" aria-label="Delete chat" data-delete="'+x.id+'">'+icon('trash')+'</button></div>').join('')||
    '<div class="empty">'+(state.chats.length?'No matching chats':'Start a conversation to find it here later.')+'</div>';
}
const starters = [
  [
    ['cap', 'What programs does Alumnx offer?'],
    ['brief', 'Find AI Engineer jobs', true],
    ['doc', 'Upload a resume', 'upload'],
  ],
  [
    ['calendar', 'When does the next cohort start?'],
    ['cap', 'Compare the two Accelerator plans'],
    ['brief', 'Find Data Engineer jobs', true],
  ],
  [
    ['user', 'Who is eligible for mentorship?'],
    ['cap', 'What will I build in week 4?'],
    ['chat', 'Tell me about alumni success stories'],
  ]
];
let group=0;
function prompts() {
  return starters[group].map(([i,title,action],j) =>
    '<button data-card="'+j+'">'+icon(i)+'<span>'+h(title)+'</span>'+
    '<span class="cue">'+icon(action==='upload'?'clip':action?'edit':'arrow')+'</span></button>'
  ).join('');
}
function welcome(){
  return '<div class="welcome"><div class="intro"><div><h1>Where to next?</h1>'+
    '<p>Explore programs and find jobs that fit you.</p></div>'+
    '<img class="landscape" src="/guide.svg" alt=""></div>'+
    '<div id="homeComposer"></div><div class="prompts">'+
    '<div class="promptTitle">Try asking<button id="shuffle" aria-label="Show different suggestions">'+icon('shuffle')+'Shuffle</button></div>'+
    '<div id="examples">'+prompts()+'</div></div></div>';
}
function profileCard(p){
  const details = [...p.roles,...p.education,p.experience].filter(Boolean);
  const priority = p.priority || [];
  const focus = priority.length ? '<p class="focus">Priority skills · '+h(priority.join(', '))+'</p>':'';
  const other = p.skills.filter(s=>!priority.includes(s));
  return '<details class="profile"><summary>'+icon('doc')+'<span><b>Resume summary</b><small>'+
    h([...details,p.skills.length+' skills'].join(' · '))+'</small></span>'+icon('down')+'</summary>'+
    '<div>'+focus+(other.length?'<p>'+(priority.length?'Other skills':'Skills')+' · '+h(other.join(', '))+'</p>':'')+'</div></details>';
}
function listing(job,n,jobs=[]){
  const [title,...org]=job.title.split(/ at /i);
  const company=job.company||org.join(' at ');
  const peers=jobs.filter(other=>other!==job&&other.title===job.title&&other.company===job.company);
  const distinct=(job.listed_skills||[]).filter(skill=>peers.every(other=>!other.listed_skills?.includes(skill)));
  const focus=peers.length&&distinct.length?'Also listed: '+distinct.slice(0,3).join(', '):'';
  const ref=peers.length && !focus && peers.some(other=>other.location===job.location&&other.experience===job.experience)
    ? job.url.match(/^https:\/\/(?:www\.)?alumnx\.com\/jobs\/([a-z0-9-]+)\/?$/i)?.[1] : '';
  const details=[company,job.location,job.experience,ref?'Listing '+ref:''].filter(Boolean).join(' · ');
  const reasons=job.why.split(' · ');
  // Earlier saved replies may list priority skills twice.
  const priority=reasons.find(s=>s.startsWith('Priority skills: '))?.slice(17).split(', ')||[];
  const why=reasons.map(s=>{
    if(priority.length&&s.startsWith('Shared skills: ')){
      const extra=s.slice(15).split(', ').filter(skill=>!priority.includes(skill));
      if(!extra.length)return '';
      s='Also shared: '+extra.join(', ');
    }
    return '<span class="'+(/gap|seniority/i.test(s)?'caution':'')+'">'+h(s)+'</span>';
  }).join('');
  return '<article><span class="rank">'+String(n+1).padStart(2,'0')+'</span><div>'+
    link(job.url,title)+(details?'<div class="employer">'+h(details)+'</div>':'')+
    '<div class="reasons">'+why+(focus?'<span>'+h(focus)+'</span>':'')+'</div></div></article>';
}
function bubble(t,index){
  const pro=t.profile?profileCard(t.profile):'';
  const fallback=t.stages.some(stage=>stage.model==='Local fallback');
  const origin=t.answer_mode||(fallback?'Local fallback':'');
  const status=origin?'<span class="'+(origin==='Local fallback'?'fallback':'answer-mode')+'">'+h(origin)+'</span>':'';
  const jobs=t.jobs.length?'<div class="listings">'+t.jobs.map(listing).join('')+'</div>':'';
  let source=t.sources.map(s=>s.startsWith('Original')?link(kb,s):/^(Participant|Overview)/.test(s)?h(s):link(kb,'Knowledge base · '+s)).join(' ');
  if(t.portal||t.topic==='board')source+=link('https://alumnx.com/jobs','Alumnx Jobs');
  if(t.topic==='blog')source+=link('https://alumnx.com/blog','Alumnx blog');
  return '<div class="mine">'+h(t.question)+'<small>'+time(t.created)+icon('ticks')+'</small></div>'+
    '<div class="reply"><img src="/logo.svg" alt="Alumnx"><div><div class="bubble">'+pro+'<div class="answer">'+h(t.answer)+'</div>'+jobs+(source?'<div class="ref">'+source+'</div>':'')+'<small>'+time(t.created)+'</small></div>'+
    '<div class="actions">'+labels.map((l,n)=>'<button title="'+l+'" aria-label="'+l+'" class="icon '+faces[n]+'" data-rate="'+index+':'+n+'" aria-pressed="'+(t.feedback===l)+'">'+icon(faces[n])+'</button>').join('')+
    '<button title="Copy answer" aria-label="Copy answer" class="icon" data-copy="'+index+'">'+icon('copy')+'</button><button data-usage="'+index+'">'+status+num(tokens(t.usage))+' tokens · '+usd(t.usage.cost)+'</button></div></div></div>';
}
function mountComposer(atHome) {
  document.body.classList.toggle('home',atHome);
  $(atHome?'#homeComposer':'main')?.append?.(footer);
}
function showChat(){
  const c=state.chats.find(x=>x.id===active);
  $('#heading').innerHTML='<span>'+h(c?.title||'Alumnx Assistant')+'</span>';
  stream.ariaLabel='Conversation';
  $('#tools').innerHTML='<button id="usage" title="Conversation usage">'+icon('cost')+
    '<span>'+(c?num(tokens(c))+' tokens':'Usage')+'</span></button>';
  $('#usage').onclick=()=>usage(turns);
  stream.innerHTML=turns.length?'<div class="transcript">'+turns.map((t,i)=>
    (!i||date(t.created)!==date(turns[i-1].created)?'<div class="day">'+date(t.created)+'</div>':'')+bubble(t,i)
  ).join('')+'</div>':welcome();
  mountComposer(!turns.length);
  resize();
  const latest=stream.querySelector?.('.reply:last-child');
  stream.scrollTop=!latest?0:latest.offsetHeight>stream.clientHeight
    ? stream.scrollTop+latest.getBoundingClientRect().top-stream.getBoundingClientRect().top-16
    : stream.scrollHeight;
  updateJump();
}
function updateJump(){
  $('#jump').hidden=section!=='chat'||!turns.length||stream.scrollHeight-stream.scrollTop-stream.clientHeight<100;
}
$('#jump').onclick=()=>{stream.scrollTop=stream.scrollHeight};
stream.onscroll=updateJump;
function render(){
  document.body.classList.toggle('dashboard',section==='analytics');
  $('#analytics').classList.toggle('active',section==='analytics');
  historyList();
  if(section==='analytics'){
    mountComposer(false);
    dashboard();
    updateJump();
  }else showChat();
}
async function openChat(id=''){
  if(busy)return;
  compact();
  const navigation=++pendingChat;
  const result=id?await api('chat/'+id):[];
  if(navigation!==pendingChat||busy)return;
  const sameChat=id===active;
  if(!sameChat&&message.value&&(!active||state.chats.some(c=>c.id===active))){
    drafts.set(active,message.value);
  }
  if(!id&&!$('#search').hidden)toggleSearch();
  section='chat';admin=null;active=id;turns=result;
  localStorage.setItem('lastChat',active);
  message.value=sameChat?(id?message.value:''):(drafts.get(id)||'');
  drafts.delete(id);
  selectFile(null);
  render();
}
$('#new').onclick=async ()=>{await openChat();if(innerWidth>760)message.focus()};
$('#analytics').onclick=()=>{if(!busy){pendingChat++;compact();section='analytics';render()}};
$('#privacy').onclick=()=>modal('Guest workspace','<p>Chats are saved on the server and linked to this browser by a private cookie. Delete a chat in the sidebar to remove its messages, profile and ratings.</p><p>When you upload a resume, we process the file in memory. Alumnx Jobs receives a skills profile or the search terms. No file is kept.</p><p>For grounded answers and sentiment, questions, recent context and PDF excerpts may be sent to '+h(state.rag_provider||'Gemini')+'. Avoid private details.</p><b>Gemini · '+(state.gemini?'Configured':'Local mode')+'</b><br><b>Alumnx Jobs · '+(state.portal?'Configured':'Disconnected')+'</b>');
function usage(items){
  const stages=items.flatMap(t=>t.stages);
  const totals={};
  stages.forEach(s=>{const id=s.name+' · '+s.model;const line=totals[id]??={input:0,output:0,cost:0};for(let k in line)line[k]+=s[k]});
  modal(items===turns?'Conversation usage':'Response usage','<p>'+items.length+(items.length===1?' response · ':' responses · ')+num(sum(stages,'input')+sum(stages,'output'))+' tokens</p><table><thead><tr><th>Stage</th><th>In</th><th>Out</th><th>USD</th></tr></thead><tbody>'+
   [...Object.entries(totals),['Total',{input:sum(stages,'input'),output:sum(stages,'output'),cost:sum(stages,'cost')}]].map(([id,s])=>'<tr><td>'+h(id)+'</td><td>'+num(s.input)+'</td><td>'+num(s.output)+'</td><td>'+usd(s.cost)+'</td></tr>').join('')+'</tbody></table><p>Estimates use model-reported tokens and configured rates. Local processing uses no paid tokens. Failed calls without usage data are excluded.</p>');
}
function selectFile(f, allowReview=false){
  if(f&&(!/\.(pdf|docx?)$/i.test(f.name)||f.size>5242880))return notify('Choose a PDF, DOC or DOCX smaller than 5 MB.');
  file=f; review=!!f&&allowReview; $('#file').value='';$('#pending').hidden=!file;
  $('#pending').innerHTML=f?icon('doc')+h(f.name)+(review?' &middot; Skill review':'')+'<button class="icon" aria-label="Remove file" id="remove">'+icon('close')+'</button>':'';
  const label=file?'Change file':'Upload a resume';
  $('#attach span').textContent=$('#attach').title=$('#attach').ariaLabel=label;
  message.hidden=!!file;
  message.disabled=!!file||busy; message.placeholder=file?'Send to find matching jobs':'Ask about programs, jobs or career paths…';resize();
}
$('#attach').onclick=()=>{if(busy)return;modal('Upload a resume','<p>Choose a PDF, DOC or DOCX file up to 5 MB. PDFs must contain selectable text and have 12 pages or fewer.</p><p>We save a skills summary in this chat and share it with Alumnx Jobs to find matches. We discard the original file.</p>'+(state.gemini?'<label class="review"><input type="checkbox" id="review"><span>Prioritize my skills<small>If selected, only role and skill labels are shared with Google for this review.</small></span></label>':'')+'<button id="choose" class="primary">'+icon('clip')+'Choose file</button>')};
$('#file').onchange=e=>selectFile(e.target.files[0],nextReview);
function resize(){
  message.style.height='auto';
  message.style.height=Math.max(24,Math.min(120,message.scrollHeight||24))+'px';
  document.body.classList.toggle('draft',!!file||!!message.value.trim());
  $('#attach').disabled=busy;
  $('#send').disabled=busy||(!message.value.trim()&&!file);
}
message.oninput=resize;
message.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('#composer').requestSubmit()}};
$('#composer').onsubmit=async e=>{
  e.preventDefault();
  const q=file?'Match my resume to jobs':message.value.trim();
  if(!q||busy)return;
  const draft=message.value;
  let sent=false;
  pendingChat++;
  busy=true;message.disabled=true;message.value='';resize();
  const id=active||Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  if(!turns.length){mountComposer(false);stream.innerHTML='<div class="transcript"></div>'}
  $('.transcript').insertAdjacentHTML('beforeend','<div class="mine">'+h(q)+'</div><div class="typing">'+(file?'Reading your resume':'Thinking')+'<span>•••</span></div>');
  stream.scrollTop=stream.scrollHeight;
  try{
    const result=await api('chat/'+id+(file?'?ext='+file.name.split('.').pop()+(review?'&review=true':''):''),{method:'POST',body:file||q});
    turns.push(result);sent=true;active=id;localStorage.setItem('lastChat',id);
    message.value=file?draft:'';file=null;
    state=await api('state');
  }catch(err){if(!sent)message.value=draft;notify(err.message)}
  finally{busy=false;selectFile(file,review);render();if(innerWidth>760)message.focus()}
};
function chart(title,data,mood=false){
  const denom=Object.values(data).reduce((a,b)=>a+b,0);
  if(mood){
    const rows=labels.map((label,i)=>{
      const count=data[label]||0;
      const share=denom?Math.round(count*100/denom)+'%':'—';
      return '<div class="sentimentRow">'+icon(faces[i])+'<span>'+label+'</span><b>'+num(count)+'</b><small>'+share+'</small></div>';
    });
    const bar=labels.map((l,i)=>'<div class="'+faces[i]+'" style="width:'+((data[l]||0)*100/(denom||1))+'%"></div>').join('');
    return '<div class="panel mood"><h3>'+title+'</h3>'+
      '<div class="track" aria-hidden="true">'+bar+'</div>'+rows.join('')+
      '<small>'+num(denom)+(title.startsWith('Human')?' user rating':' inferred rating')+(denom===1?'':'s')+'</small></div>';
  }
  const names=Object.keys(data).sort((a,b)=>data[b]-data[a]);
  return '<div class="panel"><h3>'+title+'</h3>'+names.map(k=>'<div class="barlabel">'+h(k)+'<b>'+num(data[k]||0)+'</b></div><div class="track"><div style="width:'+((data[k]||0)*100/(denom||1))+'%"></div></div>').join('')+(!denom?'<small>No data yet</small>':'')+'</div>';
}
function dashboard(){
  stream.ariaLabel='Analytics';
  stream.scrollTop=0;
  const all=admin||state.chats;
  const aggregate=k=>{const out={};all.forEach(c=>Object.entries(c[k]).forEach(([l,v])=>out[l]=(out[l]||0)+v));return out};
  const human=aggregate('human'),rated=Object.values(human).reduce((a,b)=>a+b,0);
  $('#heading').innerHTML='<button id="backToChat">'+icon('back')+'Back to chat</button>';
  $('#tools').innerHTML='<button id="scope">'+(admin?'Back to my chats':'Operator view')+'</button>';
  stream.innerHTML='<div class="overview"><h1>'+(admin?'All workspaces':'Chat analytics')+'</h1><p>All time · '+all.length+(all.length===1?' chat · ':' chats · ')+rated+(rated===1?' rated reply':' rated replies')+'</p><div class="stats">'+
    [['Questions',sum(all,'count')],['Happy ratings',rated?Math.round((human.Happy||0)*100/rated)+'%':'—'],['Tokens',num(sum(all,'input')+sum(all,'output'))],['Estimated cost',usd(sum(all,'cost'))]].map(([l,v])=>'<div class="panel"><small>'+l+'</small><strong>'+v+'</strong></div>').join('')+
    '</div><div class="charts">'+chart('Question topics',aggregate('categories'))+chart('Human provided',human,true)+chart('AI evaluated',aggregate('ai'),true)+'</div><p>Happy ratings count only user feedback. The assistant estimates sentiment for unrated replies.</p><div class="panel"><h3>Conversation breakdown</h3><div class="scroll"><table><thead><tr><th>Chat</th><th>Turns</th><th>Human</th><th>AI</th><th>In</th><th>Out</th><th>USD</th></tr></thead><tbody>'+
    all.map(c=>'<tr><td><button data-detail="'+c.id+'">'+h(c.title)+'</button></td><td data-label="Turns">'+c.count+'</td>'+['human','ai'].map(k=>'<td data-label="'+(k==='human'?'Human':'AI')+'">'+labels.map((l,n)=>'<span title="'+l+'">'+icon(faces[n])+(c[k][l]||0)+'</span>').join(' ')+'</td>').join('')+'<td data-label="In">'+c.input+'</td><td data-label="Out">'+c.output+'</td><td data-label="USD">'+usd(c.cost)+'</td></tr>').join('')+'</tbody></table></div>'+(!all.length?'<p>Start a chat to see its breakdown here.</p>':'')+'</div></div>';
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 const d=b.dataset;
 try{
  if(d.chat){
    if(d.chat===active&&section==='chat'){compact();return}
    await openChat(d.chat);
  }
  if(d.delete&&!busy)modal('Delete conversation?','<p>Messages, resume details and analytics for this conversation will be permanently removed.</p><button class="primary danger" data-confirm="'+d.delete+'">Delete chat</button>');
  if(d.confirm){await api('chat/'+d.confirm,{method:'DELETE'});drafts.delete(d.confirm);dialog.close();state=await api('state');if(active===d.confirm)await openChat();else render()}
  if(b.id==='shuffle'){
    group=(group+1)%starters.length;
    $('#examples').innerHTML=prompts();
  }
  if(d.card!==undefined&&!busy){
    const [,q,action]=starters[group][Number(d.card)];
    if(action==='upload')$('#attach').click();
    else if(!file){
      const draft=message.value.trim();
      message.value=q;
      resize();message.focus();
      if(action)message.setSelectionRange(5,q.length-5);
      else if(!draft)$('#composer').requestSubmit();
    }else notify('Send or remove the attachment first.');
  }
  if(b.id==='backToChat'){
    section='chat';admin=null;render();
  }
  if(b.id==='choose'){nextReview=!!$('#review')?.checked;dialog.close();$('#file').click()}
  if(b.id==='remove'&&!busy)selectFile(null);
  if(d.usage!==undefined)usage([turns[d.usage]]);
  if(d.copy!==undefined){const t=turns[d.copy];await navigator.clipboard.writeText([t.answer,...t.jobs.map(j=>j.title+' — '+j.url)].join('\n'));notify('Answer copied')}
  if(d.rate&&!busy){
    const [index,n]=d.rate.split(':'),t=turns[index],value=t.feedback===labels[n]?null:labels[n];
    await api('feedback/'+t.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({value})});
    t.feedback=value;
    b.closest('.actions').querySelectorAll('[data-rate]').forEach((btn,i)=>{
      btn.setAttribute('aria-pressed',String(value===labels[i]));
    });
    state=await api('state');
    if(section==='analytics'&&!admin)dashboard();
    notify(value?'Feedback saved':'Rating removed');
  }
  if(b.id==='scope'){
    if(admin){admin=null;dashboard()}else modal('Operator view','<p>Enter the operator token to see aggregated data across browsers. No message text or resumes are shown.</p><input type="password" id="token" placeholder="Operator token"><button id="unlock" class="primary">View analytics</button>')
  }
  if(b.id==='unlock'){admin=await api('admin',{headers:{Authorization:'Bearer '+$('#token').value}});$('#token').value='';dialog.close();dashboard()}
  if(d.detail){
    const c=(admin||state.chats).find(x=>x.id===d.detail);
    modal(c.title,chart('Question topics',c.categories)+chart('Human provided',c.human,true)+chart('AI evaluated',c.ai,true)+'<p>'+c.input+' in · '+c.output+' out · '+usd(c.cost)+'</p>'+(admin?'':'<button class="primary" data-reopen="'+c.id+'">Open chat</button>'))
  }
  if(d.reopen){dialog.close();await openChat(d.reopen)}
 }catch(err){if(dialog.open)dialog.close();notify(err.message)}
});
(async()=>{try{state=await api('state');const last=localStorage.getItem('lastChat');await openChat(state.chats.find(c=>c.id===last)?.id)}catch(err){notify(err.message);render()}})();
