// Run from project root with Node 18+ and the path to the project Python interpreter.
process.env.PYTHONUTF8='1';
const python=process.argv[2] || 'python';
const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const {execFileSync}=require('node:child_process');
const runpy=code=>execFileSync(python,['-c','import app; c=app.app.test_client();'+code],{encoding:"utf-8"});
const html=runpy('print(c.get("/model").get_data(as_text=True))');
const nodes=Object.fromEntries([...html.matchAll(/id="([a-z0-9-]+)"/g)].map(m=>[m[1],{style:{},value:0,get valueAsNumber(){return Number(this.value)}}]));
nodes.cases.textContent=html.match(/id="cases">([^<]+)<\/script>/)[1];
const fetch=async(url,params)=>({ok:true,json:async()=>JSON.parse(runpy('print(c.post("/api/rain-rank",json='+params.body+').get_data(as_text=True))'))});
const ctx=vm.createContext({fetch,document:{getElementById:id=>nodes[id]}});
vm.runInContext(fs.readFileSync("static/model.js","utf8"),ctx);
(async()=>{
 const examples=JSON.parse(nodes.cases.textContent);
 for(let i=0;i<examples.length;i++){
   nodes.case.value=i;nodes.case.onchange();
   assert.equal(nodes.total.textContent,examples[i].week_mm+" mm");
   assert.equal(nodes['model-score'].textContent,examples[i].rank+' / 100');
 }
 for(let i=0;i<7;i++)nodes["day-"+i].value=0;
 nodes.experiment.oninput();assert(nodes['model-output'].hidden);
 await nodes.experiment.onsubmit({preventDefault(){}});
 assert.equal(nodes['model-score'].textContent,'0 / 100');
 assert.match(nodes['pattern-state'].textContent,/Custom/);
 nodes.restore.onclick();assert.match(nodes['pattern-state'].textContent,/Historical/);
 console.log('PASS: all '+examples.length+' actual held-out examples, interactive edits, API scoring and restore.');
})().catch(e=>{console.error(e);process.exitCode=1})