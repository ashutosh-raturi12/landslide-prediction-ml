const $ = id => document.getElementById(id);
const layers=['stations','weather','terrain','vegetation','soil'];
const titles = {stations:'Station rainfall · 24 h',weather:'Modelled rain · 24 h',terrain:'Elevation & slope',vegetation:'Vegetation · NDVI',soil:'Surface soil · 0–5 cm'};
const sources={stations:'Station records · IMD',weather:'Open-Meteo · rain + showers',terrain:'Copernicus GLO-30 · ~30 m surface model',vegetation:'Sentinel-2 L2A · 10 m red / NIR, 20 m cloud mask',soil:'ISRIC SoilGrids · 250 m predictions'};
function add(parent,tag,text,cls=''){
  const node=document.createElement(tag);
  node.textContent=text;
  node.className=cls;
  parent.append(node);
  return node;
}
function range(lo,hi,unit){
  if(!Number.isFinite(lo) || !Number.isFinite(hi)) return 'Unavailable';
  return (lo===hi?String(lo):lo+' – '+hi)+unit;
}
function renderRain(weatherReading){
  const panel=$('rain-panel');
  if(!panel) return;
  panel.hidden=false;
  panel.replaceChildren();
  const header=add(panel,'div','','row');
  const title=add(header,'div','');
  add(title,'div','Experimental · Rainfall rank','eyebrow');
  add(title,'h2','Recent rainfall');
  add(header,'a','Explore historical cases →').href='/model';
  const s=weatherReading?.signal;
  if(!s){
    add(panel,'p',weatherReading===undefined?'Loading the previous seven days…':
      'Rain ranking unavailable. The weather service must supply seven complete days for a model cell.','muted');
    return;
  }
  const blocks=add(panel,'div','','ranks');
  function stat(label,key,unit,context){
    const item=add(blocks,'div',label);
    add(item,'strong',range(s[key].min,s[key].max,unit));
    add(item,'small',context);
  }
  stat('Previous day · rainfall rank','one_day_rank',' / 100',range(s.last_day_mm.min,s.last_day_mm.max,' mm')+' on '+s.end);
  stat('Seven-day model · rank','rank',' / 100',range(s.week_mm.min,s.week_mm.max,' mm')+' over the week');
  const coverage=add(blocks,'div','Weather coverage');
  add(coverage,'strong',s.valid+' / '+s.cells+' cells');
  add(coverage,'small','Complete weeks · Open-Meteo');
  add(panel,'small','Seven complete days before '+s.target+' (IST). Ranges cover sampled cells.');
  add(panel,'p','Higher ranks mean wetter conditions relative to historical scores from 2008–2014. These ranks are not landslide probabilities. The previous day alone ranked reports better in testing.','note');
  add(panel,'small','Recent Open-Meteo model data differs from historical ERA5. Performance on this live feed is unverified.');
}

function metric(box,label,stats,unit,coverageLabel='of grid sampled'){
  add(box,'p',label);
  add(box,'b',stats?range(stats.min,stats.max,unit):'Unavailable');
  if(stats && (stats.count>1 || stats.coverage<100)) add(box,'small','Median '+stats.median+unit+' · '+stats.coverage+'% '+coverageLabel);
}
function showFact(id,data){
  const box=$('fact-'+id);
  box.replaceChildren();
  if(id!=='soil') add(box,'h3',titles[id]);
  if(!data || (Array.isArray(data)&&!data.length)){
    add(box,'b','Unavailable');
    if(id==='stations') add(box,'small','No current station reading for this selection.');

  }else if(id==='stations'){
    if(mode==='point' && !data.some(x=>x.coincident)) add(box,'p','No reading at pin. Nearby stations only.');
    for(const item of data){
      add(box,'b',item.mm+' mm');
      add(box,'small',item.name+' · '+item.source+' · '+item.end);
      if(item.distance_m!==null) add(box,'small',item.coincident?'At selected point':item.distance_m.toFixed(1)+' m from pin');
    }
  }else if(id==='weather'){
    add(box,'b',range(data.min,data.max,' mm'));
    add(box,'small','Through '+data.end+' · '+data.valid+' of '+data.cells+' model cells · '+data.samples+' sample locations');
    const list=add(box,'details','');
    add(list,'summary','7-day rain forecast');
    for(const day of data.forecast) add(list,'small',day.date+' · '+range(day.min,day.max,' mm'));
    if(mode==='point' && data.model_centres.length) add(box,'small','Model centre (lon, lat) '+data.model_centres[0].join(', '));
  }else if(id==='terrain'){
    const coverage=data.sample_locations?'of sample locations':'of grid sampled';
    metric(box,'Elevation',data.elevation,' m',coverage);
    metric(box,'Local slope',data.slope,'°',coverage);
    if(!data.sample_locations) metric(box,'Surrounding slope · 500 m',data.surroundings,'°');
  }else if(id==='vegetation'){
    metric(box,'Clear pixels',data.ndvi,'');
    add(box,'small',data.date+' · '+data.id);
  }else if(id==='soil'){
    for(const name of ['clay','sand','silt']) metric(add(box,'div','','mineral'),name,data[name],'%');
  }
  add(box,'small',data?.source || sources[id]);
}
const report=$('report');
const mode=report.dataset.mode;
function showTexture(data){
  const root=$('texture');
  root.replaceChildren();
  const texture=data?.texture;
  if(!texture?.valid){
    add(root,'p','Texture unavailable. Complete sand, silt and clay readings at the same sample are required.','note');
    return;
  }
  for(const tag of document.querySelectorAll('.soil-tags span')){
    if(texture.types.some(item=>item.name===tag.textContent)){
      tag.classList.add('present');
      tag.setAttribute('aria-label',tag.textContent+' in this selection');
    }
  }
  if(mode==='point'){
    add(root,'strong',texture.types[0].name,'soil-type');
    add(root,'small','Estimated surface texture at the selected point.');
    return;
  }
  add(root,'p','Texture mix · '+texture.valid+' of '+texture.samples+' sampled locations');
  for(const item of texture.types){
    const row=add(root,'div','','row texture-row');
    add(row,'span',item.name);
    add(row,'b',item.percent===0?'<0.01%':item.percent===100 && texture.types.length>1?'>99.99%':item.percent+'%');
    const bar=add(root,'div','','meter');
    add(bar,'div','').style.width=item.percent+'%';
  }
  add(root,'small','Shares use classified samples inside the boundary. Multiple locations can share one SoilGrids pixel.');
}
async function loadLayer(id){
  let data=null;
  try{
    const response=await fetch('/api/map/'+id+'?'+report.dataset.query);
    if(response.ok) data=(await response.json()).data;
  }catch{}
  if($('rain-panel')){
    renderRain(data);
  }else{
    if(id==='soil') showTexture(data);
    showFact(id,data);
  }
}
if($('rain-panel')) loadLayer('weather');
else{
  $('checked').textContent='Requested '+new Date().toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST';
  for(const id of layers) loadLayer(id);
}
