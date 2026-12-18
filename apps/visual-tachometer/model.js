/* Pure numerical functions; usable from Node and browser. */
const Model = (function buildModel(){
  const R=5.9/.147, K=(5.9-.011*R)/2000;
  function electrical(rpm,ratio,load,k=K,resistance=R){
    if(![rpm,ratio,load,k,resistance].every(Number.isFinite)||rpm<0||ratio<=0||load<=0||k<=0||resistance<0) throw Error("Invalid model inputs");
    const generatorRPM=rpm*ratio, openVoltage=k*generatorRPM, current=openVoltage/(resistance+load);
    return {generatorRPM,openVoltage,current,voltage:current*load,power:current*current*load,extrapolated:generatorRPM>2000};
  }
  function angleDelta(a,b){return Math.atan2(Math.sin(b-a),Math.cos(b-a));}
  function speed(a,b,dt,maxRPM){
    if(!(dt>0)||!(maxRPM>0)||dt*maxRPM/60>=.5) return null;
    const rpm=angleDelta(a,b)*60/(2*Math.PI*dt);
    return Math.abs(rpm)>maxRPM?null:rpm;
  }
  function integrate(a,b,start,end,maxGap=.35){
    const dt=b.t-a.t;
    if(!a.valid||!b.valid||!(dt>0)||dt>maxGap)return {energy:0,covered:0,rpmSeconds:0,extrapolated:false};
    const lo=Math.max(a.t,start),hi=Math.min(b.t,end);
    if(hi<=lo)return {energy:0,covered:0,rpmSeconds:0,extrapolated:false};
    const f=(x,key)=>a[key]+(b[key]-a[key])*(x-a.t)/dt;
    return {energy:(f(lo,"power")+f(hi,"power"))/2*(hi-lo),covered:hi-lo,rpmSeconds:(f(lo,"rpm")+f(hi,"rpm"))/2*(hi-lo),extrapolated:a.extrapolated||b.extrapolated};
  }
  function hue(r,g,b){
    const max=Math.max(r,g,b),min=Math.min(r,g,b),d=max-min;
    if(!d)return [0,0,max/255];
    let h=max===r?(g-b)/d:max===g?2+(b-r)/d:4+(r-g)/d;
    return [(h*60+360)%360,d/max,max/255];
  }
  // Sample a small patch, rather than trusting a single noisy camera pixel.
  function sampleMarker(data,w,h,x,y){
    const channels=[[],[],[]];
    for(let j=Math.max(0,y-2);j<=Math.min(h-1,y+2);j++)
      for(let i=Math.max(0,x-2);i<=Math.min(w-1,x+2);i++){
        const at=(j*w+i)*4;
        for(let k=0;k<3;k++)channels[k].push(data[at+k]);
      }
    if(!channels[0].length)return null;
    const rgb=channels.map(a=>a.sort((a,b)=>a-b)[Math.floor(a.length/2)]);
    const [hueValue,s,v]=hue(...rgb);
    // Allow dark/less saturated ink, while rejecting nearly gray or black pixels.
    if(s<.20||v<.12)return null;
    return {hue:hueValue,s,v,rgb};
  }
  function matches(h,s,v,target,tolerance){
    if(typeof target==="number")return s>=.45&&v>=.23&&Math.abs((h-target+540)%360-180)<=tolerance;
    // Match the selected marker's brightness and saturation too. A dark red
    // dot and tan cardboard often have similar hue, but different brightness.
    const satWindow=Math.max(.12,Math.min(.24,target.s*.45));
    const valueWindow=Math.max(.10,Math.min(.22,target.v*.35));
    return s>=.14&&v>=.08&&Math.abs((h-target.hue+540)%360-180)<=tolerance
      &&Math.abs(s-target.s)<=satWindow&&Math.abs(v-target.v)<=valueWindow;
  }
  // Connected components retain separate objects even when several share a hue.
  // Downsample the mask to reduce per-frame work on mobile devices.
  function blobs(data,w,h,center,radius,target,tolerance,roi=null){
    const stride=2,band=Math.max(8,radius*.19);
    const x0=Math.max(0,Math.floor(roi?roi.x0:center.x-radius-band));
    const y0=Math.max(0,Math.floor(roi?roi.y0:center.y-radius-band));
    const x1=Math.min(w-1,Math.ceil(roi?roi.x1:center.x+radius+band));
    const y1=Math.min(h-1,Math.ceil(roi?roi.y1:center.y+radius+band));
    const cols=Math.floor((x1-x0)/stride)+1,rows=Math.floor((y1-y0)/stride)+1;
    if(cols<=0||rows<=0)return [];
    const mask=new Uint8Array(cols*rows),inner=Math.max(0,radius-band)**2,outer=(radius+band)**2;
    for(let j=0;j<rows;j++)for(let i=0;i<cols;i++){
      const x=x0+i*stride,y=y0+j*stride,d2=(x-center.x)**2+(y-center.y)**2;
      if(!roi&&(d2<inner||d2>outer))continue;
      const p=(y*w+x)*4,[hh,s,v]=hue(data[p],data[p+1],data[p+2]);
      if(matches(hh,s,v,target,tolerance))mask[j*cols+i]=1;
    }
    const out=[],queue=new Int32Array(mask.length);
    for(let start=0;start<mask.length;start++){
      if(!mask[start])continue;
      let head=0,tail=1,n=0,sx=0,sy=0,minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity,touchesEdge=false;
      queue[0]=start;mask[start]=0;
      while(head<tail){
        const k=queue[head++],i=k%cols,j=Math.floor(k/cols),x=x0+i*stride,y=y0+j*stride;
        n++;sx+=x;sy+=y;minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
        if(i===0||j===0||i===cols-1||j===rows-1)touchesEdge=true;
        for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){
          if(!dx&&!dy)continue;
          const ni=i+dx,nj=j+dy;if(ni<0||ni>=cols||nj<0||nj>=rows)continue;
          const next=nj*cols+ni;if(mask[next]){mask[next]=0;queue[tail++]=next;}
        }
      }
      if(n<3)continue;
      const x=sx/n,y=sy/n,width=maxX-minX+stride,height=maxY-minY+stride,area=n*stride*stride;
      out.push({x,y,angle:Math.atan2(y-center.y,x-center.x),radius:Math.hypot(x-center.x,y-center.y),
        pixels:n,area,width,height,fill:area/(width*height),touchesEdge});
    }
    return out;
  }
  function localBackground(data,w,h,hit){
    // Color of the material immediately around the marker is a soft clue,
    // helpful for discriminating red ink on cardboard from red room objects.
    const channels=[[],[],[]],rx=hit.width*.85+2,ry=hit.height*.85+2;
    for(let i=0;i<16;i++){
      const a=i*Math.PI/8,x=Math.round(hit.x+rx*Math.cos(a)),y=Math.round(hit.y+ry*Math.sin(a));
      if(x<0||x>=w||y<0||y>=h)continue;
      const p=(y*w+x)*4;for(let k=0;k<3;k++)channels[k].push(data[p+k]);
    }
    if(channels[0].length<8)return null;
    return channels.map(a=>a.sort((a,b)=>a-b)[Math.floor(a.length/2)]);
  }
  function selectMarker(data,w,h,center,x,y,tolerance=24){
    const color=sampleMarker(data,w,h,x,y);
    if(!color)return {error:"color"};
    const radius=Math.hypot(x-center.x,y-center.y),size=Math.max(12,Math.min(45,Math.round(Math.min(w,h)*.065)));
    const candidates=blobs(data,w,h,center,radius,color,tolerance,{x0:x-size,y0:y-size,x1:x+size,y1:y+size})
      .filter(c=>!c.touchesEdge&&c.fill>.22&&Math.hypot(c.x-x,c.y-y)<=Math.max(7,Math.min(c.width,c.height)*.7))
      .sort((a,b)=>Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y));
    if(!candidates.length)return {error:"shape"};
    const hit=candidates[0];
    return {hit,profile:{...color,area:hit.area,width:hit.width,height:hit.height,background:localBackground(data,w,h,hit)}};
  }
  function trackingHint(last,mt,maxRPM){
    if(!last)return {ambiguity:.4};
    if(!Number.isFinite(last.mt))return {angle:last.angle,gate:.65,weight:1.5,ambiguity:.15};
    const dt=mt-last.mt;
    const maxTravel=dt*maxRPM*2*Math.PI/60;
    if(!(dt>0))return {angle:last.angle,gate:.25,weight:1.7,ambiguity:.18};
    const hasSpeed=Number.isFinite(last.rpm);
    // A long loss is not a license to lock onto another object. Give up the
    // track rather than report a false speed from a stationary distractor.
    if(dt>.5||(!hasSpeed&&maxTravel>=Math.PI))return {expired:true};
    const expected=hasSpeed?last.rpm*2*Math.PI/60*dt:0;
    // Narrow prediction gate even across missed frames. We don't use that
    // prediction to calculate RPM; it only chooses among visible candidates.
    return {angle:last.angle+expected,gate:hasSpeed?.20+Math.min(.70,maxTravel*.25):Math.min(Math.PI,maxTravel+.16),
      ...(maxTravel<Math.PI?{from:last.angle,maxDelta:maxTravel+.12}:{}),weight:hasSpeed?1.7:1,ambiguity:.18};
  }
  function detect(data,w,h,center,radius,target,tolerance=24,hint=null){
    if(hint?.expired)return null;
    const candidates=blobs(data,w,h,center,radius,target,tolerance);
    const calibrated=typeof target==="object"&&target.area>0;
    const band=Math.max(8,radius*.19),ranked=[];
    for(const c of candidates){
      if(c.touchesEdge||c.fill<.17)continue;
      let score=.35*Math.abs(c.radius-radius)/band;
      if(calibrated){
        const areaRatio=c.area/target.area;
        if(areaRatio<.24||areaRatio>4.5||Math.max(c.width,c.height)>Math.max(target.width,target.height)*3.8)continue;
        // Permit elongated blobs from motion blur; prefer the trained footprint.
        score+=.6*Math.abs(Math.log(areaRatio))+.24*Math.abs(Math.log((c.width+c.height)/(target.width+target.height)));
        if(target.background){
          const background=localBackground(data,w,h,c);
          if(background)score+=.65*Math.hypot(...background.map((v,i)=>(v-target.background[i])/255));
        }
      }
      if(hint&&Number.isFinite(hint.angle)){
        if(Number.isFinite(hint.from)&&Math.abs(angleDelta(hint.from,c.angle))>hint.maxDelta)continue;
        const distance=Math.abs(angleDelta(hint.angle,c.angle));
        if(distance>hint.gate)continue;
        score+=hint.weight*distance/Math.max(.12,hint.gate);
      }
      ranked.push({c,score});
    }
    ranked.sort((a,b)=>a.score-b.score);
    if(!ranked.length)return null;
    // An unresolved tie is not an RPM measurement. Avoid silently switching dots.
    if(ranked.length>1&&ranked[1].score-ranked[0].score<(hint?.ambiguity??.22))return null;
    return ranked[0].c;
  }
  return {R,K,electrical,angleDelta,speed,integrate,hue,sampleMarker,selectMarker,trackingHint,detect};
})();
if(typeof module==='object')module.exports=Model;
