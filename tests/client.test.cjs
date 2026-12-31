// Dependency-free smoke test for the UI render functions. No browser required.
const vm = require("node:vm");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const elements = new Map();
const storage = new Map();
function element(id) {
  const classes = new Set();
  if (!elements.has(id)) elements.set(id, {
    value:"",classList:{
      toggle(name,on){if(on)classes.add(name);else classes.delete(name)},
      contains(name){return classes.has(name)}
    },style:{},dataset:{},showModal(){},focus(){},
  });
  return elements.get(id);
}
const context = vm.createContext({
  document:{querySelector:element,querySelectorAll:()=>[],addEventListener(){},body:element("body")},
  localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},innerWidth:1200,window:{addEventListener(){}},
  fetch:async ()=>({ok:true,json:async()=>({chats:[]})}),setTimeout,clearTimeout
});
vm.runInContext(fs.readFileSync("web/client.js","utf8"),context);
setImmediate(async ()=>{
  const theme=element("#theme");
  assert.ok(element("body").classList.contains("dark"));
  assert.equal(theme.ariaLabel,"Use light mode");
  assert.ok(!storage.has("appearance"));
  theme.onclick();
  assert.ok(!element("body").classList.contains("dark"));
  assert.equal(theme.ariaLabel,"Use dark mode");
  assert.equal(storage.get("appearance"),"light");
  theme.onclick();
  assert.ok(element("body").classList.contains("dark"));
  assert.equal(storage.get("appearance"),"dark");
  assert.match(element("#stream").innerHTML,/Explore programs/);
  vm.runInContext('turns=[{question:"<img onerror=bad>",answer:"<script>",sources:[],profile:null,created:1,jobs:[],stages:[],usage:{input:0,output:0,cost:0}}];render();usage(turns)',context);
  assert.ok(!element("#stream").innerHTML.includes("<script>"));
  assert.ok(!element("#stream").innerHTML.includes("onerror=bad>"));
  assert.match(element("#contents").innerHTML,/Total/);
  vm.runInContext('section="analytics";render()',context);
  assert.match(element("#stream").innerHTML,/AI evaluated/);
  assert.match(element("#stream").innerHTML,/Human provided/);
  element("#message").scrollHeight=0;
  vm.runInContext('openChat()',context);
  assert.equal(element("#message").style.height,"24px");
  vm.runInContext("state.gemini=true",context);
  element("#attach").onclick();
  assert.equal(element("h2").textContent,"Upload a resume");
  assert.doesNotMatch(element("#contents").innerHTML,/fictional|gemini|résumé/i);
  assert.match(element("#contents").innerHTML,/type="checkbox" id="review">/);
  assert.match(element("#contents").innerHTML,/shared with Google/);
  vm.runInContext('selectFile({name:"test.pdf",size:100},true)',context);
  assert.match(element("#pending").innerHTML,/Skill review/);
  vm.runInContext('selectFile({name:"test.pdf",size:100})',context);
  assert.doesNotMatch(element("#pending").innerHTML,/Skill review/);
  const card=vm.runInContext('profileCard({skills:["SQL"],priority:["SQL"],roles:[],education:[]})',context);
  assert.match(card,/Priority skills/);
  assert.doesNotMatch(card,/gemini|résumé/i);
  assert.match(card,/<details/);
  vm.runInContext("state.gemini=false;selectFile(null)",context);
  assert.equal(element("#attach").ariaLabel,"Upload a resume");
  element("#attach").onclick();
  assert.doesNotMatch(element("#contents").innerHTML,/fictional|gemini|résumé|checkbox/i);
  const row=vm.runInContext('listing({title:"Analyst",url:"https://alumnx.com/jobs/123",why:"Priority skills: SQL · Shared skills: Python, SQL · Early-career role"},0)',context);
  assert.match(row,/Also shared: Python</);
  assert.doesNotMatch(row,/Python, SQL/);
  const pair=vm.runInContext(`[
    {title:"Engineer at Example",url:"https://alumnx.com/jobs/a1",why:"Python",experience:"0-4 yrs",listed_skills:["Python","JavaScript"]},
    {title:"Engineer at Example",url:"https://alumnx.com/jobs/a2",why:"Python",experience:"2-5 yrs",listed_skills:["Python","FastAPI"]}
  ].map(listing)`,context);
  assert.match(pair[0],/0-4 yrs.*Also listed: JavaScript/);
  assert.match(pair[1],/2-5 yrs.*Also listed: FastAPI/);
  const old=vm.runInContext(`["a1","a2"].map(id=>({title:"Engineer at Example",url:"https://alumnx.com/jobs/"+id,why:"Python"})).map(listing)`,context);
  assert.match(old[0],/Listing a1/);
  assert.match(old[1],/Listing a2/);
  const chart=vm.runInContext('chart("Human provided",{"Happy":3,"Neutral":1},true)',context);
  assert.match(chart,/75%/);
  assert.match(chart,/4 user ratings/);
  context.fetch=async ()=>({ok:true,json:async()=>[]});
  vm.runInContext('selectFile(null);state.chats=[{id:"saved",title:"Example"}];message.value="Find jobs"',context);
  await vm.runInContext('openChat("saved")',context);
  assert.equal(element("#message").value,"");
  element("#message").value="Unsent follow-up";
  await vm.runInContext('openChat()',context);
  assert.equal(element("#message").value,"Find jobs");
  await vm.runInContext('openChat("saved")',context);
  assert.equal(element("#message").value,"Unsent follow-up");
  console.log("UI smoke checks passed");
});
