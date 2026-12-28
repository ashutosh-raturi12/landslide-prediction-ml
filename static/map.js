const $ = id => document.getElementById(id);
const colors = {High:'#c53838',Moderate:'#de941e',Low:'#16866f',Unavailable:'#8a969f'};
const slopeColors = {'0–15°':'#c9e3f1','15–30°':'#5ba9cb','30–45°':'#1d6496','45°+':'#242961'};
const layers=['stations','weather','terrain','vegetation','soil'];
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
let reportsVisible=true, events=[], reportLayer, autoFetch, archive=false;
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

function reset(next){
  clearTimeout(autoFetch);
  $('source-label').textContent=archive?'Saved map':'Online';
  $('readings').hidden=true;
  $('readings').replaceChildren();
  if(controller) controller.abort();
  controller=null;
  if(plot) plot.clear();
  if(map) for(const layer of [selection,zoneLayer,slopeLayer]) if(layer) map.removeLayer(layer);
  info=selection=zoneLayer=slopeLayer=null;
  $('fit').disabled=$('slope').disabled=true;

  mode=next;
  check.disabled=false;
  check.textContent='Check Risk';
  check.setAttribute('aria-busy','false');
  check.setAttribute('form',mode==='town'?'search':'coords');
  $('search').hidden=mode!=='town';
  $('coords').hidden=mode!=='point';
  for(const id of ['town','point']) $(id).setAttribute('aria-pressed',String(id===mode));
  showLayer('zones');
  $('more-readings').href=reportUrl('readings');
  $('summary').replaceChildren();
  add($('summary'),'h3',mode==='town'?'Try a town':'Drop a pin');
  add($('summary'),'p',mode==='town'?'Readings load when you choose a listed town. Check Risk opens its report.':'Click the map or enter coordinates. Check Risk opens a report for the selected cell.');
  if(mode==='town'){
    const list=add($('summary'),'div','','quick');
    for(const name of ['Joshimath','Nainital','Dehradun']){
      const btn=add(list,'button',name);
      btn.type='button';
      btn.onclick=()=>{ archive=false; $('name').value=name; fromFields(); };
    }
  }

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
  const types=data.soil?.texture?.types || [];
  const texture=add(root,'div','','reading');
  add(texture,'span','Soil texture');
  add(texture,'b',data.soil===undefined?'Loading…':types.length>1?types.length+' textures':types[0]?.name || 'Unavailable');
  if(types.length>1) add(root,'small',types.map(t=>t.name).join(' · '));
  if(data.soil?.clay) metric('Clay',data.soil,data.soil.clay,'%');
  if(town && data.terrain?.sample_locations){
    add(root,'small','Terrain sampled at '+data.terrain.sample_locations+' locations · 90 m model');
  }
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
function range(lo,hi,unit){
  if(!Number.isFinite(lo) || !Number.isFinite(hi)) return 'Unavailable';
  return (lo===hi?String(lo):lo+' – '+hi)+unit;
}
async function analyse(next,params){
  reset(next);
  controller=new AbortController();
  const signal=controller.signal;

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
    pane.replaceChildren();
    add(pane,'h3',info.name);
    add(pane,'small',info.source);
    add(pane,'small','Select Check Risk to open the full report.');
    const readings={};
    quickReadings(readings);
    await Promise.all(['zones',...layers].map(async id=>{
      const data=await fetchOne(id).catch(()=>null);
      if(signal.aborted) return;
      if(id==='zones'){
        paintZones(data);
        if(!data) add(pane,'small','Susceptibility layer unavailable. Check Risk will retry.','error');
      }else{
        readings[id]=data;
        quickReadings(readings);
        if(id==='terrain' && data?.overlay && (data.slope||data.surroundings)){
          if(plot){plot.setSlope(data);slopeLayer=data;}
          else slopeLayer=L.imageOverlay(data.overlay,data.bounds,{interactive:false});
          $('slope').disabled=false;
        }
      }
    }));
  }catch(error){
    if(signal.aborted) return;
    controller=null;
    check.disabled=false;
    check.textContent='Check Risk';
    pane.replaceChildren();
    add(pane,'h2','Selection unavailable');
    if(!archive) add(pane,'a','View saved map data').href=reportUrl('risk')+'&source=archive';
    add(pane,'p',error.message==='Failed to fetch'?'Cannot reach the dashboard. Check that the Flask server is running.':error.message,'error');
    if(next==='town' && error.message!=='Failed to fetch') add(pane,'small','Try another town or select a map point to check only that location.');
  }
}
function fields(){
  const result=mode==='town'?{town:$('name').value.trim()}:{lat:$('lat').value,lon:$('lon').value};
  if(archive) result.source='archive';
  return result;
}
function reportUrl(page){
  return '/'+page+'?'+new URLSearchParams(fields());
}
function validFields(){
  return $(mode==='town'?'search':'coords').reportValidity();
}
function fromFields(){
  if(validFields()) return analyse(mode,fields());
}
check.onclick=event=>{
  event?.preventDefault();
  if(!validFields()) return;
  clearTimeout(autoFetch);
  check.textContent='Opening report…';
  check.setAttribute('aria-busy','true');
  check.disabled=true;
  window.location.assign(reportUrl('risk'));
};
$('more-readings').onclick=e=>{
  e.preventDefault();
  if(validFields()) window.location.assign(reportUrl('readings'));
};
$('town').onclick=()=>{archive=false; reset('town');};
$('point').onclick=()=>{archive=false; reset('point');};
$('fit').onclick=fit;
$('slope').onclick=()=>showLayer('slope');
$('zones').onclick=()=>showLayer('zones');
for(const id of ['search','coords']) $(id).onsubmit=e=>{e.preventDefault();fromFields();};
const knownTowns=new Set(Array.from($('town-options').options, x=>x.value.toLowerCase()));
for(const field of ['name','lat','lon']) $(field).oninput=()=>{
  archive=false;
  reset(mode);
  if(field==='name' && knownTowns.has($('name').value.trim().toLowerCase())){
    autoFetch=setTimeout(fromFields,450);
  }
};
function pick(lat,lon){
  archive=false;
  $('lat').value=lat;
  $('lon').value=lon;
  const pending=analyse('point',{lat,lon});
  if(window.matchMedia?.('(max-width:890px)').matches){
    $('coords').scrollIntoView({block:'start'});
  }
  return pending;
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
window.addEventListener('pageshow',event=>{
  if(event.persisted){
    check.disabled=false;
    check.setAttribute('aria-busy','false');
    check.textContent='Check Risk';
    if(info) fromFields();
  }
});
const route=new URLSearchParams(window.location.search);
archive=route.get('source')==='archive';
if(route.has('town')){
  $('name').value=route.get('town');
  reset('town');
  fromFields();
}else if(route.has('lat') && route.has('lon')){
  $('lat').value=route.get('lat');
  $('lon').value=route.get('lon');
  reset('point');
  fromFields();
}else reset('town');
loadReports();
