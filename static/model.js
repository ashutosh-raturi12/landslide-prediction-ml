const $=id=>document.getElementById(id);
const cases=JSON.parse($('cases').textContent);
const inputs=Array.from({length:7},(_,i)=>$('day-'+i));
let revision=0;
function draw(){
  const peak=Math.max(1,...inputs.map(input=>Number(input.value)));
  inputs.forEach((input,i)=>{
    $('bar-'+i).style.height=Math.max(0,100*(Number(input.value)/peak))+'%';
  });
}
function display(scores,label){
  $('pattern-state').textContent=label;
  $('model-output').hidden=false;
  $('baseline').textContent=scores.one_day_rank+' / 100';
  $('model-score').textContent=scores.rank+' / 100';
  $('total').textContent=scores.week_mm+' mm';
}
function restore(){
  revision++;
  const c=cases[$('case').value];
  const date=new Date(c.day+'T00:00:00Z');
  $('report-info').textContent='NASA GLC #'+c.ids.join(', #')+' · Trigger recorded as '+c.trigger.replaceAll('_',' ')+'. Coordinates refer to the rainfall cell.';
  inputs.forEach((input,i)=>{
    input.value=c.rain[i];
    const day=new Date(date);
    day.setUTCDate(date.getUTCDate()+i-7);
    $('label-'+i).textContent=day.toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
  });
  draw();
  display(c,'Historical input · Before '+c.day);
}
$('case').onchange=restore;
$('restore').onclick=restore;
$('experiment').oninput=()=>{
  revision++;
  draw();
  $('model-output').hidden=true;
  $('pattern-state').textContent='Custom scenario · Select Test rain pattern to recalculate.';
};
$('experiment').onsubmit=async e=>{
  e.preventDefault();
  const request=++revision;
  const rain=inputs.map(input=>input.valueAsNumber);
  const same=rain.every((v,i)=>v===cases[$('case').value].rain[i]);
  $('model-output').hidden=true;
  $('pattern-state').textContent='Checking the seven totals…';
  try{
    const res=await fetch('/api/rain-rank',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({rain})});
    const obj=await res.json();
    if(revision!==request) return;
    if(!res.ok){
      $('pattern-state').textContent=obj.error;
      return;
    }
    display(obj,same?'Historical input · Before '+cases[$('case').value].day:'Custom scenario · User-entered rain');
  }catch{
    if(revision===request) $('pattern-state').textContent='Unable to reach the model. Try again.';
  }
};
restore();
