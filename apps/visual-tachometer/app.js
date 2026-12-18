"use strict";
const $=id=>document.getElementById(id), M=Model, video=$("video"), canvas=$("preview"), ctx=canvas.getContext("2d",{willReadFrequently:true});
let mode="",stream=null,token=0,center=null,marker=null,target=0,tracker=null,lastFrame=null,fps=0,lastSample=null,test=null,rows=[],lastValidAt=0,live=null,clock=0;
const configIDs=["ratio","load","limit","warmup","duration","radius","wind","k","resistance","defaults","tolerance","recal","reselect","camera","manual"];
const n=id=>$(id).valueAsNumber, now=()=>performance.now()/1000;
function settings(){const out={};for(const id of ["ratio","load","limit","warmup","duration","radius","wind","k","resistance"]){if(!$(id).checkValidity()||!Number.isFinite(n(id)))throw Error("Check "+id+" setting.");out[id]=n(id);}return out;}
function setText(id,s){if($(id).textContent!==s)$(id).textContent=s;}
function status(s){setText("status",s);if(mode==="camera"&&!$("view").hidden)setText("trackingStatus",s);}
function step(s,state="pending"){setText("calibrationStep",s);$("calibrationBox").dataset.state=state;}
function phase(s,error=false){setText("phase",s);$("phase").dataset.error=String(error);}
function startBlocked(message){phase(message,true);}
function updateReselect(){ $("reselect").disabled=!!test||!center||!stream; }
function show(id,value,digits=0){setText(id,Number.isFinite(value)?value.toFixed(digits):"—");}
function resetTrack(){tracker=null;lastFrame=null;fps=0;live=null;lastSample=null;show("fps",NaN);}
function calibration(){
 setText("diagnostic","");center=null;marker=null;resetTrack();clearMetrics();$("markerColor").hidden=true;updateReselect();
 step("1 of 2 · Tap the center of the hub.");status("Turbine must be stopped during calibration.");
 phase("Select the hub and marker before starting.");
}
function selectDot(){
 setText("diagnostic","");marker=null;resetTrack();clearMetrics();$("markerColor").hidden=true;updateReselect();
 step("2 of 2 · Tap the center of the colored dot on one blade.");
 status("Hub selected. Tap the dot, not the hub or bare cardboard.");
 phase("Hub selected. Select the colored dot before starting.");
}
function stopCamera(){token++;if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;video.srcObject=null;resetTrack();$("view").hidden=true;}
function switchMode(next){if(test)return;stopCamera();mode=next;center=null;marker=null;$("manualPanel").hidden=next!=="manual";if(next==="manual"){status("Manual mode · enter a rotor RPM.");phase("Manual mode ready.");}else if(next===""){status("Camera stopped.");phase("Choose camera or manual mode.");}else{phase("Waiting for camera…");}clearMetrics();}
function clearMetrics(){for(const id of ["rpm","gen","power","volts","amps","voc","tip","tsr"])show(id,NaN);$("direction").textContent="—";}
async function startCamera(){
 if(test)return;switchMode("camera");const ticket=token;
 if(!navigator.mediaDevices?.getUserMedia){const msg="Camera unavailable. Use HTTPS or localhost in Chrome, or manual mode.";status(msg);startBlocked(msg);return;}
 try{
 const s=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:"environment"},width:{ideal:640},height:{ideal:480},frameRate:{ideal:60}}});
 if(ticket!==token){s.getTracks().forEach(t=>t.stop());return;}stream=s;video.srcObject=s;await video.play();
 if(ticket!==token)return;
 $("view").hidden=false;calibration();loop(ticket);
 }catch(e){if(ticket===token){stopCamera();const msg="Camera error: "+e.message+". Try Chrome on localhost/HTTPS, allow permission, or manual mode.";status(msg);startBlocked(msg);}}
}
function loop(ticket){
 if(ticket!==token||!stream)return;
 const callback=(t,meta)=>{if(ticket!==token||!stream)return;try{const mt=meta?.mediaTime??video.currentTime;if(video.readyState>=2&&mt!==lastFrame)frame(mt,t/1000);}catch(e){status("Camera processing error: "+e.message);tracker?.resetMotion();lastSample=null;live=null;clearMetrics();}loop(ticket);};
 if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(callback);else requestAnimationFrame(t=>callback(t,null));
}
function frame(mt,t){
 if(!video.videoWidth||!video.videoHeight)return;
 const w=Math.min(640,video.videoWidth),h=Math.round(w*video.videoHeight/video.videoWidth);
 if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;if(center||marker){if(test)finishTest(t);calibration();}else resetTrack();}
 if(lastFrame!==null&&mt>lastFrame){const f=1/(mt-lastFrame);fps=fps?fps*.8+f*.2:f;}lastFrame=mt;show("fps",fps,1);
 ctx.drawImage(video,0,0,w,h);
 if(!center||!marker)return drawOverlay(null);
 let cfg;try{cfg=test?.cfg||settings();}catch(e){status(e.message);tracker?.resetMotion();return;}
 const data=ctx.getImageData(0,0,w,h).data;
 if(!tracker)tracker=M.createTracker(marker.angle,NaN);
 // Try the original calibrated color first, then add blur-tolerant candidates
 // if nothing was recognized. Both modes use the same motion validation.
 let candidates=M.rankCandidates(data,w,h,center,marker.radius,target,n("tolerance"));
 if(!candidates.length)candidates=M.rankCandidates(data,w,h,center,marker.radius,target,n("tolerance"),true);
 // Even if there are strict matches, they might be unrelated stationary
 // objects while the real dot is smeared. Include relaxed candidates which
 // aren't already represented by a stricter match.
 else if(tracker.needsExpandedSearch(candidates,mt,cfg.limit)){
   const relaxed=M.rankCandidates(data,w,h,center,marker.radius,target,n("tolerance"),true);
   for(const item of relaxed)if(!candidates.some(p=>Math.hypot(p.c.x-item.c.x,p.c.y-item.c.y)<Math.max(4,Math.min(p.c.width,p.c.height)*.4)))candidates.push({...item,score:item.score+.25});
   candidates.sort((a,b)=>a.score-b.score);candidates=candidates.slice(0,18);
 }
 const result=tracker.update(candidates,mt,cfg.limit),{hit,rpm,smooth,stage,count}=result;
 drawOverlay(hit);
 setText("diagnostic",count+" candidate"+(count===1?"":"s")+" · "+(stage==="tracking"?"RPM locked":stage==="reacquired"?"lock recovered":stage==="reacquiring"?"checking motion":"searching"));
 if(rpm!==null){
   status("Tracking marker · "+(Math.abs(smooth)<2?"stationary":smooth>0?"clockwise":"counterclockwise")+" (viewed from camera)");
   step("Calibration complete · Tracking","ready");
   consume({rpm:Math.abs(smooth),signed:smooth,rawRPM:Math.abs(rpm),t,valid:true,candidates:count,stage,fps});
 }else{
   step("Calibration complete · "+(stage==="reacquired"?"Marker recovered":"Searching for marker"),"pending");
   status(stage==="reacquired"?"Marker found again — checking the next frame.":count?"Checking candidate motion. Keep the camera fixed.":"Marker not visible — improve lighting or move the dot nearer the hub before retrying.");
   consume({t,valid:false,candidates:count,stage,fps});
 }
}
function drawOverlay(hit){
 if(!center)return;ctx.save();ctx.strokeStyle="#78e0b2";ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(center.x-10,center.y);ctx.lineTo(center.x+10,center.y);ctx.moveTo(center.x,center.y-10);ctx.lineTo(center.x,center.y+10);ctx.stroke();
 if(marker){ctx.setLineDash([5,5]);ctx.beginPath();ctx.arc(center.x,center.y,marker.radius,0,2*Math.PI);ctx.stroke();ctx.setLineDash([]);}
 if(hit){ctx.strokeStyle="#fff";ctx.beginPath();ctx.arc(hit.x,hit.y,Math.max(6,Math.max(hit.width||0,hit.height||0)/2+3),0,2*Math.PI);ctx.stroke();ctx.beginPath();ctx.moveTo(center.x,center.y);ctx.lineTo(hit.x,hit.y);ctx.stroke();}ctx.restore();
}
canvas.addEventListener("click",e=>{
 if(test||mode!=="camera"||!stream)return;
 const r=canvas.getBoundingClientRect(),x=Math.round((e.clientX-r.left)*canvas.width/r.width),y=Math.round((e.clientY-r.top)*canvas.height/r.height);
 if(!video.videoWidth||!video.videoHeight)return;if(!center){center={x,y};selectDot();return;}
 if(marker)return;
 const radius=Math.hypot(x-center.x,y-center.y);if(radius<15){step("2 of 2 · Dot too close to the hub. Tap a dot farther out.","error");return;}
 ctx.drawImage(video,0,0,canvas.width,canvas.height);
 const data=ctx.getImageData(0,0,canvas.width,canvas.height).data;
 const selected=M.selectMarker(data,canvas.width,canvas.height,center,x,y,n("tolerance"));
 if(selected.error){
   step(selected.error==="color"?"2 of 2 · Dot color too faint. Tap its center or use a brighter sticker.":"2 of 2 · No distinct dot at this tap. Tap the middle of the dot while stopped.","error");
   status(selected.error==="color"?"A distinct colored dot is required.":"Try a smaller, clearly defined colored dot or adjust hue tolerance.");
   return;
 }
 const {hit,profile}=selected,mt=lastFrame;
 target=profile;marker={radius:hit.radius,angle:hit.angle};resetTrack();tracker=M.createTracker(hit.angle,mt??NaN);setText("diagnostic","Dot calibrated · looking for consecutive frames");updateReselect();
 $("swatch").style.backgroundColor="rgb("+profile.rgb.join(",")+")";$("markerColor").hidden=false;
 step("Calibration complete · Ready to start","ready");
 status("Dot selected. Start the turbine when safe, then start the timed test.");
 phase("Ready · calibration complete.");drawOverlay(hit);
});
function consume(s){
 if(!Number.isFinite(s.t))return;let cfg;
 try{cfg=test?.cfg||settings();}catch(e){clearMetrics();$("warning").textContent=e.message;return;}
 if(s.valid){
 const e=M.electrical(s.rawRPM??s.rpm,cfg.ratio,cfg.load,cfg.k,cfg.resistance),display=M.electrical(s.rpm,cfg.ratio,cfg.load,cfg.k,cfg.resistance);
 Object.assign(s,e);s.rpmForEnergy=s.rawRPM??s.rpm;lastValidAt=now();live=s;
 show("rpm",s.rpm,1);show("gen",display.generatorRPM);show("power",display.power,3);show("volts",display.voltage,2);show("amps",display.current*1000,1);show("voc",display.openVoltage,2);
 $("direction").textContent=mode==="manual"?"manual":Math.abs(s.signed)<2?"stationary":s.signed>0?"CW":"CCW";
 const tip=2*Math.PI*cfg.radius/100*s.rpm/60;show("tip",cfg.radius>0?tip:NaN,2);show("tsr",cfg.radius>0&&cfg.wind>0?tip/cfg.wind:NaN,2);
 }else{live=null;clearMetrics();}
 const warnings=[];if(s.extrapolated)warnings.push("Generator > 2,000 RPM: extrapolated model, not a verified safe speed.");
 if(mode==="camera"&&fps&&cfg.limit>=fps*15)warnings.push("Low sampling margin: aim for ≥4 frames/revolution at the expected maximum. Aliasing can occur even with a visible marker.");
 if(!s.valid)warnings.push("No valid RPM — excluded from energy. Searching automatically.");
 $("warning").textContent=warnings.join("\n");
 if(test){
 const q=test;
 if(lastSample){const z=M.integrate(lastSample,s,q.start,q.finish);q.energy+=z.energy;q.covered+=z.covered;q.rpmSeconds+=z.rpmSeconds;q.extrapolated=q.extrapolated||z.extrapolated;}
 if(s.t>=q.start&&s.t<=q.finish){
 if(s.valid)q.peak=Math.max(q.peak,s.rpm);
 rows.push({t:s.t-q.start,valid:s.valid,rpm:s.rpm,rawRPM:s.rawRPM??s.rpm,generatorRPM:s.generatorRPM,voltage:s.voltage,current:s.current,power:s.power,energy:q.energy,extrapolated:!!s.extrapolated,candidates:s.candidates,stage:s.stage,fps:s.fps});
 }
 }lastSample=s;
}
function lock(on){for(const id of configIDs)$(id).disabled=on;$("start").disabled=on;$("end").disabled=!on;$("stopCamera").disabled=on;updateReselect();}
function startTest(){
 if(test)return;
 if(mode!=="manual"){
   if(!stream){startBlocked("Start the camera or choose Manual RPM first.");return;}
   if(!center){startBlocked("Step 1: Tap the hub center in the camera view.");return;}
   if(!marker){startBlocked("Step 2: Tap the colored dot on a blade. The dashed ring confirms calibration.");return;}
 }
 let cfg;try{cfg=settings();}catch(e){startBlocked(e.message+" See Test setup below.");return;}
 if(mode==="manual"&&(!Number.isFinite(n("manualRPM"))||!$("manualRPM").checkValidity())){startBlocked("Enter a valid manual RPM.");return;}
 const t=now();test={cfg,mode,start:t+cfg.warmup,finish:t+cfg.warmup+cfg.duration,energy:0,covered:0,rpmSeconds:0,peak:0,extrapolated:false};rows=[];lastSample=null;$("summary").textContent="";$("export").disabled=true;lock(true);renderTest(t);
}
let completed=null;
function finishTest(t=now()){
 if(!test)return;const q=test;const elapsed=Math.max(0,Math.min(t,q.finish)-q.start);completed={...q,elapsed,rows:rows.slice()};test=null;lock(false);$("export").disabled=false;
 phase(q.covered<=0?"No valid measurement · test ended":elapsed>=q.cfg.duration-.01?"Test complete":"Test ended early",q.covered<=0);
 $("summary").textContent=(q.covered<=0?"No valid measurement; 0% coverage is not zero joules. ":q.covered<elapsed-.1?"Incomplete tracking: energy is for covered intervals only. ":"")+(q.extrapolated?"Generator model extrapolated beyond 2,000 RPM. ":"")+(q.mode==="manual"?"Manual simulation. ":"")+"No missing intervals were filled.";
 renderStats(completed,elapsed);
}
function renderStats(q,elapsed){
 show("energy",q.covered>0?q.energy:NaN,2);const coverage=elapsed>0?Math.min(100,100*q.covered/elapsed).toFixed(1)+"%":"—";setText("coverage",coverage);setText("liveCoverage",coverage);show("average",q.covered?q.rpmSeconds/q.covered:NaN,1);show("peak",q.covered?q.peak:NaN,1);plot(q.cfg.duration);
}
function renderTest(t){
 if(!test)return;const q=test,elapsed=Math.max(0,Math.min(t,q.finish)-q.start);
 phase(t<q.start?"Warm-up: "+Math.ceil(q.start-t)+" s":"Capture: "+elapsed.toFixed(1)+" / "+q.cfg.duration+" s");
 $("progress").value=elapsed/q.cfg.duration;renderStats(q,elapsed);
 if(t>=q.finish)finishTest(t);
}
function plot(duration){
 const c=$("plot"),p=c.getContext("2d"),w=c.width,h=c.height,left=50,top=15,bottom=h-28,right=w-12;
 p.clearRect(0,0,w,h);p.fillStyle="#adc4d0";p.font="13px system-ui";const max=Math.max(100,...rows.map(r=>r.valid?r.rpm:0));
 p.strokeStyle="#365265";for(let i=0;i<=4;i++){let y=bottom-(bottom-top)*i/4;p.beginPath();p.moveTo(left,y);p.lineTo(right,y);p.stroke();p.fillText(Math.round(max*i/4),6,y+4);}
 p.fillText("0 s",left,bottom+19);p.fillText(duration+" s",right-45,bottom+19);p.strokeStyle="#78e0b2";p.lineWidth=2;p.beginPath();let prev=null;
 for(const r of rows){if(!r.valid){prev=null;continue;}const x=left+(right-left)*r.t/duration,y=bottom-(bottom-top)*r.rpm/max;if(prev&&r.t-prev.t<.35)p.lineTo(x,y);else p.moveTo(x,y);prev=r;}p.stroke();
}
function exportCSV(){
 if(!completed)return;const q=completed, cfg=q.cfg;
 const keys=["t","valid","rpm","rawRPM","generatorRPM","voltage","current","power","energy","extrapolated","candidates","stage","fps"];
 const csv=["# KidWind Visual Tachometer v0.1.3","# mode="+q.mode+",ratio="+cfg.ratio+",load_ohm="+cfg.load+",k="+cfg.k+",internal_ohm="+cfg.resistance+",capture_s="+q.elapsed+",covered_s="+q.covered+",estimated_energy_j="+(q.covered>0?q.energy:"unavailable"),
 "elapsed_s,valid,display_rotor_rpm,raw_rotor_rpm,generator_rpm,loaded_v,current_a,power_w,energy_j,extrapolated,candidate_count,tracking_stage,camera_fps",...q.rows.map(r=>keys.map(k=>typeof r[k]==="number"?r[k].toFixed(6):r[k]??"").join(","))].join("\n");
 const url=URL.createObjectURL(new Blob([csv],{type:"text/csv"})),a=document.createElement("a");a.href=url;a.download="kidwind-tachometer-"+new Date().toISOString().replace(/[:.]/g,"-")+".csv";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
$("camera").onclick=startCamera;$("manual").onclick=()=>switchMode("manual");$("stopCamera").onclick=()=>switchMode("");$("recal").onclick=calibration;$("reselect").onclick=()=>{if(center&&!test)selectDot();};$("start").onclick=startTest;$("end").onclick=()=>finishTest();$("export").onclick=exportCSV;
$("defaults").onclick=()=>{$("k").value=M.K;$("resistance").value=M.R;};
$("k").value=M.K;$("resistance").value=M.R;
setInterval(()=>{const t=now();if(mode==="manual"){const r=n("manualRPM");consume({t,rpm:r,signed:r,valid:Number.isFinite(r)&&$("manualRPM").checkValidity()});}else if(mode==="camera"&&t-lastValidAt>.5&&live){status("Waiting for fresh camera frames — searching will resume automatically.");consume({t,valid:false});}if(test)renderTest(t);},100);
document.addEventListener("visibilitychange",()=>{if(document.hidden){tracker?.resetMotion();lastSample=null;live=null;clearMetrics();}});
window.addEventListener("pagehide",()=>{if(stream)stream.getTracks().forEach(t=>t.stop());});
if("serviceWorker" in navigator&&window.isSecureContext){navigator.serviceWorker.register("./sw.js").then(()=>$("pwa").textContent="Offline app cache registered. Install from Chrome menu if available.").catch(e=>$("pwa").textContent="Offline cache unavailable: "+e.message);}else $("pwa").textContent="For camera and offline install, open via localhost or HTTPS in a supported browser.";
