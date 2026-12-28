// Geographic plot for local data when Leaflet or the basemap is unavailable.
// No generated basemap. The coordinate labels and data footprints remain interactive.
class CoordinateGrid {
  constructor(container, onPick) {
    this.canvas=document.createElement('canvas');
    this.canvas.setAttribute('aria-label','Coordinate grid. Tap a location or enter coordinates.');
    container.replaceChildren(this.canvas);
    this.canvas.addEventListener('click',e=>{
      const {left,top,width,height}=this.canvas.getBoundingClientRect();
      const {x,y,dx,dy}=this.view;
      onPick(y-(e.clientY-top-height/2)/dy, x+(e.clientX-left-width/2)/dx);
    });
    this.resize=new ResizeObserver(()=>this.draw());
    this.resize.observe(container);
    this.themeObserver=new MutationObserver(()=>this.draw());
    this.themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    this.clear();
  }

  clear() {
    this.info=null;
    this.dataset=null;
    this.slope=null;
    this.layer='zones';
    this.draw();
  }

  select(info) {
    this.info=info;
    this.draw();
  }

  setSlope(data) {
    const image=new Image();
    this.slope={image,bounds:data.bounds};
    image.onload=()=>this.draw();
    image.src=data.overlay;
  }

  draw() {
    const canvas=this.canvas;
    const {clientWidth:w,clientHeight:h}=canvas.parentNode;
    if(!w || !h) return;
    const scale=window.devicePixelRatio||1;
    canvas.width=w*scale;
    canvas.height=h*scale;
    const ctx=canvas.getContext('2d');
    ctx.scale(scale,scale);
    const geom=this.info?.geometry;
    const pin=geom?.type==='Point';
    const parts=g=>g.type==='Polygon'?[g.coordinates]:g.coordinates;
    let west=77.45,south=28.65,east=81.2,north=31.55;
    if(pin){
      const [x,y]=geom.coordinates;
      west=x-.007; east=x+.007; south=y-.006; north=y+.006;
    }else if(geom){
      west=south=Infinity;
      east=north=-Infinity;
      for(const poly of parts(geom)) for(const [x,y] of poly[0]){
        west=Math.min(west,x); east=Math.max(east,x);
        south=Math.min(south,y); north=Math.max(north,y);
      }
      if(this.layer==='slope'){west-=.006; east+=.006; south-=.005; north+=.005;}
    }
    const x=(west+east)/2,y=(south+north)/2,cos=Math.cos(y*Math.PI/180);
    const dy=Math.min((w-65)/((east-west)*cos),(h-90)/(north-south)),dx=dy*cos;
    this.view={x,y,dx,dy};
    const X=v=>w/2+(v-x)*dx, Y=v=>h/2-(v-y)*dy;
    const dark=document.documentElement.dataset.theme==='dark';
    const outline=dark?'#ceeae4':'#13353b';
    ctx.fillStyle=dark?'#182e31':'#edf4f3';
    ctx.fillRect(0,0,w,h);
    ctx.font='12px system-ui';
    ctx.fillStyle=dark?'#aecdc9':'#526b71';
    ctx.strokeStyle=dark?'#365153':'#d0dfdf';
    ctx.beginPath();
    for(let i=-2;i<=2;i++){
      const lat=y+i*h/(5*dy),lon=x+i*w/(5*dx);
      ctx.moveTo(0,Y(lat));ctx.lineTo(w,Y(lat));
      ctx.moveTo(X(lon),0);ctx.lineTo(X(lon),h);
      ctx.fillText(lat.toFixed(4)+' N',6,Y(lat)-4);
      if(w>395 || i%2===0) ctx.fillText(lon.toFixed(4)+' E',X(lon)-28,h-9);
    }
    ctx.stroke();
    function polygon(g,color){
      for(const poly of parts(g)){
        ctx.beginPath();
        for(const ring of poly){
          for(const [i,[lon,lat]] of ring.entries()){
            if(i) ctx.lineTo(X(lon),Y(lat));
            else ctx.moveTo(X(lon),Y(lat));
          }
          ctx.closePath();
        }
        if(color){ctx.fillStyle=color;ctx.fill('evenodd');}
        else{ctx.strokeStyle=outline;ctx.lineWidth=2;ctx.stroke();}
      }
    }
    if(this.layer==='slope' && this.slope?.image.naturalWidth){
      const [[s,w],[n,e]]=this.slope.bounds;
      ctx.imageSmoothingEnabled=false;
      ctx.drawImage(this.slope.image,X(w),Y(n),X(e)-X(w),Y(s)-Y(n));
    }else if(this.layer==='zones'){
      ctx.globalAlpha=.68;
      for(const cell of this.dataset?.zones?.features||[]) polygon(cell.geometry,colors[cell.properties.level]);
      ctx.globalAlpha=1;
    }
    for(const event of this.events||[]){
      ctx.beginPath();
      ctx.arc(X(event.lon),Y(event.lat),5,0,Math.PI*2);
      ctx.fillStyle='#275ed1';
      ctx.fill();
      ctx.strokeStyle='white';ctx.lineWidth=1.5;ctx.stroke();
    }
    if(pin){
      ctx.beginPath();
      ctx.arc(w/2,h/2,9,0,Math.PI*2);
      ctx.fillStyle=colors[this.dataset?.level]||'white';
      ctx.fill();
      ctx.strokeStyle=outline;ctx.lineWidth=3;ctx.stroke();
    }else if(geom) polygon(geom);
    ctx.fillStyle=outline;ctx.font='bold 13px system-ui';
    ctx.fillText('Coordinates only  /  Basemap unavailable',10,20);
  }
}
