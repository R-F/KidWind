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
  function blurredMatch(r,g,b,h,s,v,target,tolerance){
    if(!target?.background||!target.rgb||s<.16||v<.12)return false;
    const bg=target.background,fg=target.rgb;
    const dr=fg[0]-bg[0],dg=fg[1]-bg[1],db=fg[2]-bg[2],length=dr*dr+dg*dg+db*db;
    if(length<900)return false;
    const t=((r-bg[0])*dr+(g-bg[1])*dg+(b-bg[2])*db)/length;
    if(t<.32||t>1.25)return false;
    const mix=Math.min(1,t),residual=Math.hypot(r-bg[0]-mix*dr,g-bg[1]-mix*dg,b-bg[2]-mix*db);
    return residual<=24&&Math.abs((h-target.hue+540)%360-180)<=Math.min(45,tolerance+12);
  }
  // Connected components retain separate objects even when several share a hue.
  // Downsample the mask to reduce per-frame work on mobile devices.
  function blobs(data,w,h,center,radius,target,tolerance,roi=null,allowBlur=false){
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
      if(matches(hh,s,v,target,tolerance)||(allowBlur&&blurredMatch(data[p],data[p+1],data[p+2],hh,s,v,target,tolerance)))mask[j*cols+i]=1;
    }
    const out=[],queue=new Int32Array(mask.length);
    for(let start=0;start<mask.length;start++){
      if(!mask[start])continue;
      let head=0,tail=1,n=0,sx=0,sy=0,sxx=0,syy=0,sxy=0,minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity,touchesEdge=false;
      queue[0]=start;mask[start]=0;
      while(head<tail){
        const k=queue[head++],i=k%cols,j=Math.floor(k/cols),x=x0+i*stride,y=y0+j*stride;
        n++;sx+=x;sy+=y;sxx+=x*x;syy+=y*y;sxy+=x*y;minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
        if(i===0||j===0||i===cols-1||j===rows-1)touchesEdge=true;
        for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){
          if(!dx&&!dy)continue;
          const ni=i+dx,nj=j+dy;if(ni<0||ni>=cols||nj<0||nj>=rows)continue;
          const next=nj*cols+ni;if(mask[next]){mask[next]=0;queue[tail++]=next;}
        }
      }
      if(n<3)continue;
      const x=sx/n,y=sy/n,width=maxX-minX+stride,height=maxY-minY+stride,area=n*stride*stride;
      const angle=Math.atan2(y-center.y,x-center.x),r=Math.hypot(x-center.x,y-center.y);
      const vx=sxx/n-x*x,vy=syy/n-y*y,cov=sxy/n-x*y,co=Math.cos(angle),si=Math.sin(angle);
      const radialVar=Math.max(0,co*co*vx+2*co*si*cov+si*si*vy);
      const tangentVar=Math.max(0,si*si*vx-2*co*si*cov+co*co*vy);
      out.push({x,y,angle,radius:r,radialVar,tangentVar,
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
  function rankCandidates(data,w,h,center,radius,target,tolerance=24,allowBlur=false){
    const candidates=blobs(data,w,h,center,radius,target,tolerance,null,allowBlur);
    const calibrated=typeof target==="object"&&target.area>0;
    const band=Math.max(8,radius*.19),ranked=[];
    for(const c of candidates){
      if(c.touchesEdge||c.fill<(allowBlur?.10:.17))continue;
      let score=.35*Math.abs(c.radius-radius)/band;
      if(calibrated){
        const areaRatio=c.area/target.area,sizeRatio=Math.max(c.width,c.height)/Math.max(target.width,target.height);
        if(areaRatio<(allowBlur?.14:.24)||areaRatio>(allowBlur?8:4.5)||sizeRatio>(allowBlur?7.5:3.8))continue;
        if(allowBlur&&sizeRatio>3.8&&c.radialVar>1.6*c.tangentVar)continue;
        score+=.6*Math.abs(Math.log(areaRatio))+.24*Math.abs(Math.log((c.width+c.height)/(target.width+target.height)));
        if(target.background){
          const background=localBackground(data,w,h,c);
          if(background)score+=.65*Math.hypot(...background.map((v,i)=>(v-target.background[i])/255));
        }
      }
      ranked.push({c,score});
    }
    return ranked.sort((a,b)=>a.score-b.score).slice(0,18);
  }
  function chooseCandidate(candidates,hint=null){
    if(hint?.expired)return null;
    const ranked=[];
    for(const {c,score:baseScore} of candidates){
      let score=baseScore;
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
    if(ranked.length>1&&ranked[1].score-ranked[0].score<(hint?.ambiguity??.22))return null;
    return ranked[0].c;
  }
  function detect(data,w,h,center,radius,target,tolerance=24,hint=null){
    return chooseCandidate(rankCandidates(data,w,h,center,radius,target,tolerance),hint);
  }
  // Reacquisition uses actual candidate positions over consecutive frames.
  // Keep multiple hypotheses so an attractive stationary background blob
  // cannot permanently block a moving marker. Never integrate a lost interval.
  function createTracker(anchorAngle,anchorTime=NaN){
    let last={angle:anchorAngle,mt:anchorTime,rpm:null},prior=null,tracks=[],history=[],misses=0,observations=[];
    function invalidate(){prior=null;history=[];}
    function result(hit,rpm,stage,count=0){
      if(rpm===null)return {hit,rpm:null,stage,count};
      history.push(rpm);if(history.length>5)history.shift();
      return {hit,rpm,smooth:history.reduce((a,b)=>a+b,0)/history.length,stage,count};
    }
    function update(candidates,mt,maxRPM){
      // Background objects remain at the same position from frame to frame.
      // Suppress persistent stationary candidates during motion reacquisition.
      const current=candidates.map(item=>{
        const old=observations.find(o=>Math.abs(angleDelta(o.c.angle,item.c.angle))<.012&&Math.hypot(o.c.x-item.c.x,o.c.y-item.c.y)<3);
        return {...item,stays:old?old.stays+1:1};
      });
      observations=current;
      const hint=last?trackingHint(last,mt,maxRPM):{expired:true};
      if(last&&!hint.expired){
        const eligible=Number.isFinite(last.rpm)&&Math.abs(last.rpm)>8?current.filter(item=>item.stays<3):current;
        const hit=chooseCandidate(eligible,hint);
        if(hit){
          const rpm=prior?speed(prior.angle,hit.angle,mt-prior.mt,maxRPM):null;
          // Do not train the predictor on a physically inadmissible step.
          if(!prior||rpm!==null){
            last={angle:hit.angle,mt,rpm:rpm??last.rpm};prior={angle:hit.angle,mt};misses=0;tracks=[];
            if(rpm===null)invalidate();
            prior={angle:hit.angle,mt};
            return result(hit,rpm,rpm===null?"acquiring":"tracking",candidates.length);
          }
        }
        misses++;invalidate();
        if(misses<3)return result(null,null,"searching",candidates.length);
      }
      // A stale motion lock is discarded. No need to stop the turbine to recover.
      last=null;invalidate();
      const next=[];
      for(const {c,score,stays} of current.slice(0,12)){
        if(stays>=3)continue;
        next.push({hit:c,mt,rpm:null,hits:1,score:score});
        for(const old of tracks){
          const dt=mt-old.mt;
          if(!(dt>0)||dt>.16)continue;
          const rpm=speed(old.hit.angle,c.angle,dt,maxRPM);
          if(rpm===null||Math.abs(rpm)<5)continue;
          if(old.rpm!==null&&(Math.sign(rpm)!==Math.sign(old.rpm)||Math.abs(rpm-old.rpm)>Math.max(28,Math.abs(old.rpm)*.35)))continue;
          next.push({hit:c,mt,rpm,hits:Math.min(old.hits+1,8),score:(old.score*2+score)/3+(old.rpm===null?0:.15*Math.abs(rpm-old.rpm)/Math.max(30,Math.abs(old.rpm)))});
        }
      }
      // Keep only the best distinct trajectories and always retain fresh starts.
      next.sort((a,b)=>b.hits-a.hits||a.score-b.score);
      tracks=[];
      for(const t of next){
        if(tracks.some(other=>other.hit===t.hit&&other.hits===t.hits&&((other.rpm===null&&t.rpm===null)||(other.rpm!==null&&t.rpm!==null&&Math.abs(other.rpm-t.rpm)<12))))continue;
        tracks.push(t);if(tracks.length>=36)break;
      }
      const ready=tracks.filter(t=>t.hits>=4&&t.rpm!==null).sort((a,b)=>b.hits-a.hits||a.score-b.score);
      const best=ready[0];
      const competitor=best&&ready.find(t=>t.hit!==best.hit||Math.abs(t.rpm-best.rpm)>20);
      if(best&&(!competitor||best.hits>competitor.hits||competitor.score-best.score>.2)){
        last={angle:best.hit.angle,mt,rpm:best.rpm};prior={angle:best.hit.angle,mt};tracks=[];misses=0;
        // This pair establishes a lock, but deliberately yields no RPM until
        // a fresh consecutive frame validates it.
        return result(best.hit,null,"reacquired",candidates.length);
      }
      // A unique dot in the original calibrated position can also reacquire
      // at rest. Require repeated, unambiguous observations rather than a guess.
      const stationary=candidates.length===1&&Math.abs(angleDelta(anchorAngle,candidates[0].c.angle))<.14&&candidates[0].score<.7;
      if(stationary){
        const candidate=candidates[0].c;
        if(!update.stationary||Math.abs(angleDelta(update.stationary.angle,candidate.angle))>.035)update.stationary={angle:candidate.angle,count:1};
        else update.stationary.count++;
        if(update.stationary.count>=4){last={angle:candidate.angle,mt,rpm:0};prior={angle:candidate.angle,mt};tracks=[];misses=0;update.stationary=null;return result(candidate,null,"reacquired",1);}
      }else update.stationary=null;
      return result(best?.hit??null,null,candidates.length?"reacquiring":"searching",candidates.length);
    }
    function resetMotion(){last=null;invalidate();tracks=[];misses=0;observations=[];update.stationary=null;}
    function needsExpandedSearch(candidates,mt,maxRPM){
      if(!last)return true;
      const hint=trackingHint(last,mt,maxRPM),hit=chooseCandidate(candidates,hint);
      if(!hit)return true;
      if(Number.isFinite(last.rpm)&&Math.abs(last.rpm)>8&&observations.some(o=>o.stays>=2&&Math.abs(angleDelta(o.c.angle,hit.angle))<.012))return true;
      return !!prior&&speed(prior.angle,hit.angle,mt-prior.mt,maxRPM)===null;
    }
    return {update,resetMotion,needsExpandedSearch};
  }
  return {R,K,electrical,angleDelta,speed,integrate,hue,sampleMarker,selectMarker,trackingHint,detect,rankCandidates,chooseCandidate,createTracker};
})();
if(typeof module==='object')module.exports=Model;
