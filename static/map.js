const $ = id => document.getElementById(id);
const colors = {High:'#c53838',Moderate:'#de941e',Low:'#16866f',Unavailable:'#8a969f'};
const slopeColors = {'0–15°':'#c9e3f1','15–30°':'#5ba9cb','30–45°':'#1d6496','45°+':'#242961'};
const layers=['stations','weather','terrain','vegetation','soil'];
const titles = {stations:'Station rainfall · 24 h',weather:'Modelled rain · 24 h',terrain:'Elevation & slope',vegetation:'Vegetation · NDVI',soil:'Surface soil · 0–5 cm'};
const sources={stations:'Station records · IMD or verified CSV',weather:'Open-Meteo · rain + showers',terrain:'Copernicus GLO-30 · ~30 m surface model',vegetation:'Sentinel-2 L2A · 10 m red / NIR, 20 m cloud mask',soil:'ISRIC SoilGrids · 250 m predictions'};
let plot, map, selection, zoneLayer, slopeLayer, controller, mode='town', info;
function add(parent,tag,text,cls=''){
  const node=document.createElement(tag);
  node.textContent=text;
  node.className=cls;
  parent.append(node);
  return node;
}
function swatch(parent,label,color){
  const span=add(parent,'span','');
  add(span,'i','','dot').style.backgroundColor=color;
  span.append(document.createTextNode(label));
}
let reportsVisible=true, events=[], reportLayer, weatherReading, autoFetch;
function displayReports(){
  $('reports').setAttribute('aria-pressed',String(reportsVisible));
  if(plot){
    plot.events=reportsVisible?events:[];
    plot.draw();
  }else if(reportLayer){
    if(reportsVisible) reportLayer.addTo(map);
    else map.removeLayer(reportLayer);
  }
}
async function loadReports(){
  try{
    const res=await fetch('/api/reports');
    if(!res.ok) throw Error();
    events=(await res.json()).events;
    if(!events?.length) throw Error();
    if(map){
      reportLayer=L.layerGroup();
      for(const e of events){
        const marker=L.circleMarker([e.lat,e.lon],{
          radius:5.5,color:'white',weight:1.6,fillOpacity:.88,fillColor:'#275ed1'
        });
        const tip=document.createElement('div');
        add(tip,'b','GLC #'+e.id+' · '+e.date);
        add(tip,'div',e.trigger+' · '+(e.accuracy?'within '+e.accuracy+' km':'reported as exact'));
        marker.bindTooltip(tip,{direction:'top'}).addTo(reportLayer);
      }
    }
    displayReports();
  }catch{
    events=[];
    reportsVisible=false;
    $('reports').setAttribute('aria-pressed','false');
    $('reports').disabled=true;
    $('reports').textContent='Reports unavailable';
  }
  showLayer($('slope').getAttribute('aria-pressed')==='true'?'slope':'zones');
}
if($('reports')) $('reports').onclick=()=>{
  reportsVisible=!reportsVisible;
  displayReports();
  showLayer($('slope').getAttribute('aria-pressed')==='true'?'slope':'zones');
};

function renderRain(){
  const panel=$('rain-panel');
  if(!panel) return;
  panel.hidden=false;
  panel.replaceChildren();
  const header=add(panel,'div','','row');
  const title=add(header,'div','');
  add(title,'div','Experimental · '+info.name,'eyebrow');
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

function showLayer(name){
  let slope=name==='slope' && !!slopeLayer;
  $('zones').setAttribute('aria-pressed',String(!slope));
  $('slope').setAttribute('aria-pressed',String(slope));
  const legend=$('legend');
  legend.replaceChildren();
  for(const [label,color] of Object.entries(slope?slopeColors:colors)) swatch(legend,label,color);
  if(reportsVisible && events.length) swatch(legend,'Reports 2008–18','#275ed1');
  $('mapnote').textContent=slope?'Blue shows slope angle. Faded pixels cover 500 m of surrounding terrain.':'NASA · static regional model · ~1 km pixels. Click the map for point analysis.';
  if(plot){plot.layer=slope?'slope':'zones';plot.draw();return;}
  for(const layer of [zoneLayer,slopeLayer]) if(layer) map.removeLayer(layer);
  const chosen=slope?slopeLayer:zoneLayer;
  if(chosen) chosen.addTo(map);
  if(reportsVisible && reportLayer) reportLayer.eachLayer(layer=>layer.bringToFront());
  if(selection) selection.bringToFront();
}
function fit(){
  if(!map || !selection) return;
  if(info.mode==='point') map.setView(selection.getBounds().getCenter(),Math.max(14,map.getZoom()));
  else map.fitBounds(selection.getBounds(),{padding:[28,28],maxZoom:16});
}
const check=$('check-risk');
let riskRequested, zonesData;
function reset(next){
  clearTimeout(autoFetch);
  weatherReading=undefined;
  if($('rain-panel')) $('rain-panel').hidden=true;
  riskRequested=false;
  zonesData=undefined;
  check.disabled=false;
  check.textContent='Check Risk';
  $('readings').hidden=true;
  $('readings').replaceChildren();
  if(controller) controller.abort();
  controller=null;
  if(plot) plot.clear();
  if(map) for(const layer of [selection,zoneLayer,slopeLayer]) if(layer) map.removeLayer(layer);
  info=selection=zoneLayer=slopeLayer=null;
  $('fit').disabled=$('slope').disabled=true;
  $('detail').hidden=true;
  $('facts').replaceChildren();
  mode=next;
  $('search').hidden=mode!=='town';
  $('coords').hidden=mode!=='point';
  for(const id of ['town','point']) $(id).setAttribute('aria-pressed',String(id===mode));
  showLayer('zones');
  $('summary').replaceChildren();
  if(!$('reports')) add($('summary'),'p','This server is running an older version. Launch Start-Dashboard.cmd and use the new tab to see rain rankings and reports.','note');
  add($('summary'),'h2',mode==='town'?'Explore a town':'Check a map point');
  add($('summary'),'p',mode==='town'?'Select a town to load its readings, then choose Check Risk. Or try one of these towns.':'Click the map to check a point, or enter both coordinates and select Check Risk.');
  if(mode==='town'){
    const list=add($('summary'),'div','','quick');
    for(const name of ['Joshimath','Nainital','Dehradun']){
      const btn=add(list,'button',name);
      btn.type='button';
      btn.onclick=()=>{ $('name').value=name; fromFields(true); };
    }
  }
  add($('summary'),'div','The result shows landslide susceptibility. A landslide probability for today is unavailable.','note');
}

function quickReadings(data){
  const root=$('readings');
  root.hidden=false;
  root.replaceChildren();
  const town=mode==='town';
  const gauges=data.stations?.filter(x=>town || x.coincident).map(x=>x.mm).filter(Number.isFinite) || [];
  const gaugeRain=gauges.length?range(Math.min(...gauges),Math.max(...gauges),' mm'):null;
  const metric=(label,group,stats,unit)=>{
    const row=add(root,'div','','reading');
    add(row,'span',label);
    const value=group===undefined?'Loading…':range(stats?.min,stats?.max,unit);
    add(row,'b',value);
  };
  if(gaugeRain){
    const row=add(root,'div','','reading');
    add(row,'span','Station rain · 24 h');
    add(row,'b',gaugeRain);
  }else metric('Model rain · 24 h',data.weather,data.weather,' mm');
  metric('Elevation',data.terrain,data.terrain?.elevation,' m');
  metric('Local slope',data.terrain,data.terrain?.slope,'°');
  metric('Vegetation · NDVI',data.vegetation,data.vegetation?.ndvi,'');
  metric('Soil · clay',data.soil,data.soil?.clay,'%');
  if(town && data.terrain?.sample_locations){
    add(root,'small','Terrain sampled at '+data.terrain.sample_locations+' locations · 90 m model');
  }
  const detail=add(root,'a',town?'Town ranges and sources ↓':'Point readings and sources ↓');
  detail.href='#detail';
}
function paintZones(data){
  if(plot){plot.dataset=data;plot.draw();}
  if(!map) return;
  if(info.mode==='point'){
    selection.setStyle({fillColor:colors[data?.level] || colors.Unavailable});
  }else if(data?.zones){
    zoneLayer=L.geoJSON(data.zones,{interactive:false,style:f=>({fillColor:colors[f.properties.level],fillOpacity:.54,stroke:false})});
    if($('zones').getAttribute('aria-pressed')==='true') showLayer('zones');
  }
}
function showRisk(){
  const pane=$('summary');
  pane.replaceChildren();
  add(pane,'h2',info.name);
  add(pane,'small',info.source);
  if(!riskRequested){
    add(pane,'p','Select Check Risk for the landslide susceptibility result.','note');
    return;
  }
  renderRain();
  if(zonesData===undefined){
    add(pane,'p','Reading the NASA susceptibility map…','note');
    return;
  }
  check.disabled=false;
  check.textContent='Check Risk';
  const data=zonesData;
  const town=info.mode==='town';
  const validClass=value=>Number.isInteger(value) && value>=1 && value<=5;
  const classified=town ? data?.zones?.features?.some(f=>validClass(f.properties.class))
                        : validClass(data?.class);
  if(!classified){
    add(pane,'h3','Risk unavailable','error');
    add(pane,'p','No classified NASA pixels were returned. The service may be offline or the area may be unmapped.','note');
    check.textContent='Retry Check Risk';
    return;
  }
  const result=add(pane,'div','','risk-result');
  if(window.matchMedia?.('(max-width:850px)').matches){
    requestAnimationFrame(()=>{ if(pane.contains(result)) pane.scrollIntoView({block:'nearest'}); });
  }
  if(!town){
    result.style.borderColor=colors[data.level];
    const labels=['','Very low','Low','Moderate','High','Very high'];
    add(result,'span','Landslide susceptibility');
    add(result,'strong',labels[data.class]+' · '+data.class+' / 5');
    add(pane,'small','NASA class for the roughly 1 km cell containing the pin. This cannot establish the safety of a plot.');
    return;
  }
  const p=data.percent;
  const share=level=>{
    if(p[level]===0 && data.zones.features.some(f=>f.properties.level===level)) return '<0.01%';
    if(p[level]===100 && data.zones.features.some(f=>f.properties.level!==level)) return '>99.99%';
    return p[level]+'%';
  };
  result.style.borderColor=data.high_detected?colors.High:colors.Unavailable;
  const highClass=data.zones.features.filter(f=>f.properties.class>=4);
  const label=highClass.length && highClass.every(f=>f.properties.class===5)
    ? 'Very high susceptibility' : 'High or very high susceptibility';
  add(result,'span',label);
  add(result,'strong',share('High')+' of town area');
  add(pane,'small','Land area on the static NASA map. This is not the chance of a landslide today. Rainfall does not change these classes.');
  const bar=add(pane,'div','','bar');
  for(const [level,color] of Object.entries(colors)){
    const part=add(bar,'div','');
    part.style.background=color;
    part.style.width=p[level]+'%';
    const row=add(pane,'div','','row share');
    swatch(row,level,color);
    add(row,'b',share(level));
  }
  if(data.incomplete) add(pane,'small','Partial coverage. Water and missing pixels are included under Unavailable.','error');
  add(pane,'small',data.area_km2+' km² · '+data.cells+' NASA pixels intersect the town.');
}
function requestRisk(){
  riskRequested=true;
  check.disabled=true;
  check.textContent='Checking…';
  if(info) showRisk();
}
function range(lo,hi,unit){
  if(!Number.isFinite(lo) || !Number.isFinite(hi)) return 'Unavailable';
  return (lo===hi?String(lo):lo+' – '+hi)+unit;
}
function metric(box,label,stats,unit,coverageLabel='of grid sampled'){
  add(box,'p',label);
  add(box,'b',stats?range(stats.min,stats.max,unit):'Unavailable');
  if(stats && (stats.count>1 || stats.coverage<100)) add(box,'small','Median '+stats.median+unit+' · '+stats.coverage+'% '+coverageLabel);
}
function showFact(id,data){
  const box=$('fact-'+id);
  box.replaceChildren();
  add(box,'h3',titles[id]);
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
    if(data.overlay && (data.slope||data.surroundings)){
      if(plot){plot.setSlope(data);slopeLayer=data;}
      else slopeLayer=L.imageOverlay(data.overlay,data.bounds,{interactive:false});
      $('slope').disabled=false;
    }
  }else if(id==='vegetation'){
    metric(box,'Clear pixels',data.ndvi,'');
    add(box,'small',data.date+' · '+data.id);
  }else if(id==='soil'){
    for(const name of ['clay','sand','silt']) metric(box,name,data[name],'%');
  }
  add(box,'small',data?.source || sources[id]);
}
async function analyse(next,params,checkNow=false){
  reset(next);
  controller=new AbortController();
  const signal=controller.signal;
  if(checkNow) requestRisk();
  const pane=$('summary');
  pane.textContent=mode==='town'?'Finding town boundary…':'Locating point…';
  async function fetchOne(layer){
    const res=await fetch('/api/map/'+layer+'?'+new URLSearchParams(params),{signal});
    const reply=await res.json();
    if(!res.ok) throw Error(reply.error||'Data unavailable');
    return reply.data;
  }
  try{
    const target=await fetchOne('selection');
    if(signal.aborted) return;
    info=target;
    if(plot) plot.select(target);
    if(map){
      selection=L.geoJSON(target.geometry,{interactive:false,style:f=>f.geometry.type==='Point'?{fill:true}:{weight:2.5,color:'#10363b',fill:false},
        pointToLayer:(_,latlng)=>L.circleMarker(latlng,{radius:10,color:'#10363b',weight:3,fill:true,fillOpacity:1,fillColor:'white',interactive:false})}).addTo(map);
      $('fit').disabled=false;
      fit();
    }
    showRisk();
    const readings={};
    quickReadings(readings);
    $('detail').hidden=false;
    $('checked').textContent='Requested '+new Date().toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST';
    $('scope').textContent=mode==='town'?'Ranges across available town samples. Satellite and soil readings are sampled on the terrain grid. The surrounding ring is separate.':'Remote sensing and model cells have different footprints. Station observations are shown separately.';
    for(const id of layers){
      const box=add($('facts'),'article','','fact');
      box.id='fact-'+id;
      add(box,'h3',titles[id]);
      add(box,'small','Loading…');
    }
    await Promise.all(['zones',...layers].map(async id=>{
      const data=await fetchOne(id).catch(()=>null);
      if(signal.aborted) return;
      if(id==='zones'){
        zonesData=data;
        showRisk();
        paintZones(data);
      }else{
        if(id==='weather'){
          weatherReading=data;
          if(riskRequested) renderRain();
        }
        readings[id]=data;
        quickReadings(readings);
        showFact(id,data);
      }
    }));
  }catch(error){
    if(signal.aborted) return;
    controller=null;
    check.disabled=false;
    check.textContent='Check Risk';
    pane.replaceChildren();
    add(pane,'h2','Risk unavailable');
    add(pane,'p',error.message==='Failed to fetch'?'Cannot reach the dashboard. Check that the Flask server is running.':error.message,'error');
    if(next==='town' && error.message!=='Failed to fetch') add(pane,'small','Try another town or select a map point to check only that location.');
  }
}
function fromFields(checkNow){
  if(!$(mode==='town'?'search':'coords').reportValidity()) return;
  const params=mode==='town'?{town:$('name').value.trim()}:{lat:$('lat').value,lon:$('lon').value};
  return analyse(mode,params,checkNow);
}
check.onclick=()=>{
  if(!controller || riskRequested) return fromFields(true);
  requestRisk();
};
$('town').onclick=()=>reset('town');
$('point').onclick=()=>reset('point');
$('fit').onclick=fit;
$('slope').onclick=()=>showLayer('slope');
$('zones').onclick=()=>showLayer('zones');
for(const id of ['search','coords']) $(id).onsubmit=e=>{e.preventDefault();fromFields(false);};
const knownTowns=new Set(Array.from($('town-options')?.options || [], x=>x.value.toLowerCase()));
for(const field of ['name','lat','lon']) $(field).oninput=()=>{
  reset(mode);
  if(field==='name' && knownTowns.has($('name').value.trim().toLowerCase())){
    autoFetch=setTimeout(()=>fromFields(false),450);
  }
};
function pick(lat,lon){
  $('lat').value=lat;
  $('lon').value=lon;
  analyse('point',{lat,lon},true);
}
if(window.L){
  map=L.map('map',{preferCanvas:true}).fitBounds([[28.65,77.45],[31.55,81.2]],{padding:[6,6]});
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(map);
  map.on('click',e=>pick(e.latlng.lat,e.latlng.lng));
  if(window.ResizeObserver) new ResizeObserver(()=>map.invalidateSize({pan:false})).observe($('map'));
}else{
  plot=new CoordinateGrid($('map'),pick);
  $('fit').hidden=true;
}
reset('town');
if($('reports')) loadReports();
