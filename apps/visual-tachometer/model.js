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
  function detect(data,w,h,center,radius,target,tolerance=24){
    const stride=2,band=Math.max(6,radius*.24), x0=Math.max(0,Math.floor(center.x-radius-band)),x1=Math.min(w-1,Math.ceil(center.x+radius+band)),y0=Math.max(0,Math.floor(center.y-radius-band)),y1=Math.min(h-1,Math.ceil(center.y+radius+band));
    let n=0,sx=0,sy=0,rs=0;
    for(let y=y0;y<=y1;y+=stride)for(let x=x0;x<=x1;x+=stride){
      const dx=x-center.x,dy=y-center.y,dist=Math.hypot(dx,dy);
      if(dist===0||Math.abs(dist-radius)>band)continue;
      const i=(y*w+x)*4,[hh,s,v]=hue(data[i],data[i+1],data[i+2]);
      if(!matches(hh,s,v,target,tolerance))continue;
      n++;sx+=dx/dist;sy+=dy/dist;rs+=dist;
    }
    if(n<3||Math.hypot(sx,sy)/n<.92)return null;
    const angle=Math.atan2(sy,sx),rr=rs/n;
    return {angle,x:center.x+rr*Math.cos(angle),y:center.y+rr*Math.sin(angle),pixels:n};
  }
  return {R,K,electrical,angleDelta,speed,integrate,hue,sampleMarker,detect};
})();
if(typeof module==='object')module.exports=Model;
