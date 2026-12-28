// Run from project root with Node 18+ and the path to the project Python interpreter.
process.env.PYTHONUTF8='1';
const python=process.argv[2] || 'python';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync}=require('node:child_process');
const backend=JSON.parse(execFileSync(python,['-c',`
import app, json
c=app.app.test_client()
print(json.dumps({"/api/map/"+layer+"?"+query:c.get("/api/map/"+layer+"?"+query+"&source=archive").json
                  for layer in ("selection","zones")
                  for query in ("town=Uttarkashi","town=Dehradun","lat=30.735&lon=78.45")}))
`],{encoding:'utf8',maxBuffer:4*1024*1024}));
const elements={};
class El {
  constructor(){this.nodes=[]; this.style={}; this.ownText=''; this.attrs={};this.value='';}
  set id(v){elements[v]=this;}
  append(child){this.nodes.push(child);}
  replaceChildren(){this.nodes=[]; this.ownText='';}
  set textContent(t){this.replaceChildren(); this.ownText=t;}
  get textContent(){return [this.ownText,...this.nodes.map(n=>n.textContent)].join(' ');}
  reportValidity(){return true;}
  setAttribute(k,v){this.attrs[k]=v;}
  getAttribute(k){return this.attrs[k];}
}
for(const [,name] of fs.readFileSync("templates/map.html","utf8").matchAll(/id="([a-z-]+)"/g))new El().id=name;
elements['town-options'].options=[{value:'Uttarkashi'},{value:'Dehradun'}];
const document={getElementById:id=>elements[id],createElement:()=>new El(),createTextNode:text=>({textContent:text})};
let fail=false,paused=false,resolvePaused,autoLoad;
let terrainMissing=false;
const fetch=async url=>{
  if(url==='/api/reports') return {ok:true,json:async()=>({events:[{id:'a',lat:30,lon:78}]})};
  const layer=url.split('/')[3].split('?')[0];
  if (paused && layer==='selection') await new Promise(r=>resolvePaused=r);
  if(fail && layer==='zones') throw Error('No response');
  let r=backend[url]||{data:null};
  if (layer==='soil') r={data:{texture:{types:[{name:'Loam'},{name:'Sand'}]}}};
  if (layer==='weather') r={data:{min:3,max:3,forecast:[],model_centres:[],signal:{week_mm:{min:11,max:11},last_day_mm:{min:3,max:3},rank:{min:85,max:85},one_day_rank:{min:75,max:75},valid:1,cells:1}}};
  if (layer==='stations') r={data:[{mm:0,coincident:true,distance_m:null,source:'Fixture',name:'Test',end:'Test'}]};
  if (layer==='terrain' && !terrainMissing) r={data:{slope:{min:0,median:20,max:35,count:3,coverage:100},elevation:{min:222,median:222,max:222,count:1,coverage:100}}};
  return {ok:true,json:async()=>r};
};
const location={search:'',assign(url){this.next=url}};
const ctx=vm.createContext({document,fetch,setTimeout:fn=>{autoLoad=fn;return 1},clearTimeout:()=>{autoLoad=null},AbortController,URLSearchParams,window:{location,addEventListener(){}},CoordinateGrid:class {clear(){} draw(){} select(){}}});
const run=s=>vm.runInContext(s,ctx);
run(fs.readFileSync('static/map.js','utf8'));
const button=elements['check-risk'];
const edit=(v)=>{elements.name.value=v;elements.name.oninput()};
(async()=>{
  edit('Uttarkashi');
  assert.equal(typeof autoLoad,'function');
  await autoLoad();
  assert.match(elements.readings.textContent,/0 mm/);
  assert.match(elements.readings.textContent,/0 – 35°/);
  assert.match(elements.summary.textContent,/Select Check Risk/);
  assert.match(elements.readings.textContent,/2 textures/);
  button.onclick();
  assert.equal(location.next,'/risk?town=Uttarkashi');
  assert.equal(run('plot.events.length'),1);
  elements.reports.onclick();
  assert.equal(run('plot.events.length'),0);
  edit('Dehradun');
  assert.equal(elements.readings.hidden,true);
  assert.doesNotMatch(elements.summary.textContent,/Uttarkashi/);
  terrainMissing=true;
  await run('fromFields()');
  button.onclick();
  assert.equal(location.next,'/risk?town=Dehradun');
  assert.match(elements.readings.textContent,/Unavailable/);
  await run('pick(30.735,78.45)');
  button.onclick();
  assert.equal(location.next,'/risk?lat=30.735&lon=78.45');
  elements['more-readings'].onclick({preventDefault(){}});
  assert.equal(location.next,'/readings?lat=30.735&lon=78.45');
  elements.town.onclick();
  edit('Uttarkashi');
  fail=true;
  await run('fromFields()');
  assert.match(elements.summary.textContent,/Susceptibility layer unavailable/);
  button.onclick();
  assert.equal(location.next,'/risk?town=Uttarkashi');
  fail=false;
  paused=true;
  const pending=run('fromFields()');
  edit('Dehradun');
  paused=false;
  await run('fromFields()');
  resolvePaused();
  await pending;
  assert.match(elements.summary.textContent,/Dehradun/);
  assert.doesNotMatch(elements.summary.textContent,/Uttarkashi/);
  assert.equal(run('plot.dataset.percent.High'),9.76);
  edit('Muni Ki Reti');
  button.onclick();
  assert.equal(location.next,'/risk?town=Muni+Ki+Reti');
  edit('उत्तरकाशी');
  button.onclick();
  assert.equal(new URL(location.next,'http://localhost').searchParams.get('town'),'उत्तरकाशी');
  console.log('PASS: auto-fill, missing data, town and pin report links, soil mix and stale requests');
})().catch(e=>{console.error(e);process.exitCode=1});
