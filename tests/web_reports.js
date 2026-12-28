// Run with Node 18+ from the repository root. No browser or network dependency.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');

class Element {
  constructor(){this.nodes=[];this.attrs={};this.style={};this.ownText='';this.dataset={};}
  replaceChildren(){this.nodes=[];this.ownText='';}
  append(child){this.nodes.push(child);}
  setAttribute(key,value){this.attrs[key]=value;}
  set textContent(t){this.replaceChildren();this.ownText=t;}
  get textContent(){return [this.ownText,...this.nodes.map(n=>n.textContent)].join(' ');}
}
function pageTheme(storage,systemDark=false){
  const button=new Element(),html=new Element(),listeners={};
  const system={matches:systemDark,addEventListener:(key,fn)=>listeners[key]=fn};
  const document={documentElement:html,getElementById:()=>button,addEventListener:(key,fn)=>listeners[key]=fn};
  const window={matchMedia:()=>system,addEventListener:(key,fn)=>listeners[key]=fn};
  vm.runInNewContext(fs.readFileSync('static/theme.js','utf8'),{document,window,localStorage:storage});
  listeners.DOMContentLoaded();
  return {button,html,system,listeners};
}
let saved=null;
const storage={getItem:()=>saved,setItem:(_,v)=>{saved=v;}};
let page=pageTheme(storage,true);
assert.equal(page.html.dataset.theme,'dark');
assert.equal(page.button.attrs['aria-label'],'Switch to light mode');
page.button.onclick();
assert.equal(page.html.dataset.theme,'light');
assert.equal(saved,'light');
page=pageTheme(storage,true);
assert.equal(page.html.dataset.theme,'light');
page.button.onclick();
assert.equal(page.html.dataset.theme,'dark');
assert.equal(saved,'dark');
page.listeners.storage({key:'landslide-theme',newValue:'light'});
assert.equal(page.html.dataset.theme,'light');
page.listeners.pageshow({persisted:true});
assert.equal(page.html.dataset.theme,'dark');
page=pageTheme({getItem(){throw Error();},setItem(){throw Error();}});
page.button.onclick();
assert.equal(page.html.dataset.theme,'dark');

async function report(type,mode,data){
  const nodes={}, requests=[];
  const markup=fs.readFileSync('templates/report_base.html','utf8')+fs.readFileSync('templates/'+type+'.html','utf8');
  for(const [,id] of markup.matchAll(/id="([a-z-]+)"/g))nodes[id]=new Element();
  const query=mode==='point'?'lat=30.735&lon=78.45':'town=Dehradun';
  nodes.report.dataset={mode,query};
  const tag=new Element();
  tag.textContent='Sandy loam';
  tag.classList={add:cls=>tag.cls=cls};
  nodes.textureTag=tag;
  const document={createElement:()=>new Element(),getElementById:id=>nodes[id],querySelectorAll:()=>[tag]};
  const fetch=async url=>{
    requests.push(url);
    const layer=url.split('?')[0].split('/').pop();
    if(!data[layer])throw Error('Offline fixture');
    return {ok:true,json:async()=>({data:data[layer]})};
  };
  vm.runInNewContext(fs.readFileSync('static/readings.js','utf8'),{document,fetch});
  await new Promise(resolve=>setImmediate(resolve));
  assert(requests.every(url=>url.endsWith('?'+query)));
  assert.equal(requests.length,type==='risk'?1:5);
  return nodes;
}
(async()=>{
  const rain={signal:{target:'2016-06-08',end:'2016-06-07',valid:1,cells:1,rank:{min:88,max:88},
    one_day_rank:{min:80,max:80},last_day_mm:{min:5,max:5},week_mm:{min:12,max:12}}};
  let result=await report('risk','town',{weather:rain});
  assert.match(result['rain-panel'].textContent,/88 \/ 100/);
  result=await report('risk','point',{});
  assert.match(result['rain-panel'].textContent,/unavailable/);
  const soil={texture:{valid:4,samples:5,types:[{name:'Sandy loam',percent:75},{name:'Loam',percent:25}]}};
  result=await report('readings','town',{soil});
  assert.match(result.texture.textContent,/4 of 5/);
  assert.equal(result.textureTag.cls,'present');
  assert.match(result.texture.textContent,/Sandy loam.*75%.*Loam.*25%/);
  assert.match(result['fact-terrain'].textContent,/Unavailable/);
  result=await report('readings','point',{soil:{texture:{valid:1,types:[{name:'Silt loam'}]}}});
  assert.match(result.texture.textContent,/Silt loam/);
  result=await report('readings','point',{});
  assert.match(result.texture.textContent,/Texture unavailable/);
  console.log('PASS: theme switch and persistence, point and town soil, rain ranks and missing layers');
})().catch(error=>{console.error(error);process.exitCode=1;});
