/* Dependency-free UI workflow regression test using a mocked DOM and camera.
 * It exercises the production app handlers; actual camera/browser validation
 * remains a separate physical-device test. */
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const Model=require("./model.js");
const html=fs.readFileSync(path.join(__dirname,"index.html"),"utf8");
const elements=Object.create(null);
const noop=()=>{};
const ctx={drawImage:noop,save:noop,restore:noop,beginPath:noop,moveTo:noop,lineTo:noop,stroke:noop,arc:noop,setLineDash:noop,clearRect:noop,fillText:noop};
const pixels=new Uint8ClampedArray(640*480*4);
function scene(angle=0,visible=true){
 for(let i=0;i<pixels.length;i+=4){pixels[i]=186;pixels[i+1]=141;pixels[i+2]=101;pixels[i+3]=255;}
 // Similar ink elsewhere in the room. Must not block tap-based calibration.
 for(let j=385;j<=395;j++)for(let k=315;k<=325;k++){const i=(j*640+k)*4;pixels[i]=145;pixels[i+1]=95;pixels[i+2]=96;}
 if(!visible)return;
 const x=Math.round(320+150*Math.cos(angle)),y=Math.round(240+150*Math.sin(angle));
 for(let j=y-5;j<=y+5;j++)for(let k=x-5;k<=x+5;k++){const i=(j*640+k)*4;pixels[i]=145;pixels[i+1]=95;pixels[i+2]=96;}
}
ctx.getImageData=()=>({data:pixels});
for(const match of html.matchAll(/<([a-z]+)[^>]*\bid="([^"]+)"[^>]*>/g)){
 const [tag,,id]=match,attrs=Object.fromEntries([...tag.matchAll(/([a-z]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]));
 const el=elements[id]={value:attrs.value??"",textContent:"",dataset:{},style:{},disabled:/\bdisabled\b/.test(tag),hidden:/\bhidden\b/.test(tag),get valueAsNumber(){return this.value===""?NaN:Number(this.value);},checkValidity(){const v=this.valueAsNumber;return Number.isFinite(v)&&v>=Number(attrs.min??"-Infinity")&&v<=Number(attrs.max??"Infinity");},getContext:()=>ctx,getBoundingClientRect:()=>({left:0,top:0,width:640,height:480}),addEventListener(type,fn){this[type]=fn;}};
 if(id==="video")Object.assign(el,{videoWidth:640,videoHeight:480,readyState:2,play:async()=>{},requestVideoFrameCallback:noop});
 if(id==="preview")Object.assign(el,{width:640,height:480});
 if(id==="plot")Object.assign(el,{width:640,height:220});
}
let t=0,tick;
const env={Model,document:{getElementById:id=>elements[id],addEventListener:noop},navigator:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop:noop}]})}},window:{isSecureContext:false,addEventListener:noop},performance:{now:()=>t*1000},setInterval:fn=>{tick=fn;},console};
const run=source=>vm.runInContext(source,context),context=vm.createContext(env);
run(fs.readFileSync(path.join(__dirname,"app.js"),"utf8"));
(async()=>{
 const e=elements;
 scene();
 await e.camera.onclick();
 assert.match(e.calibrationStep.textContent,/1 of 2/);
 e.start.onclick();assert.match(e.phase.textContent,/Step 1/);
 e.preview.click({clientX:320,clientY:240});
 assert.match(e.calibrationStep.textContent,/2 of 2/);
 e.start.onclick();assert.match(e.phase.textContent,/Step 2/);assert.equal(run("test"),null);
 e.preview.click({clientX:320,clientY:240});
 assert.match(e.calibrationStep.textContent,/too close/);
 e.preview.click({clientX:470,clientY:240});
 assert.match(e.calibrationStep.textContent,/complete/);assert.equal(e.markerColor.hidden,false);
 e.reselect.onclick();assert.match(e.calibrationStep.textContent,/2 of 2/);
 e.preview.click({clientX:470,clientY:240});assert.match(e.calibrationStep.textContent,/complete/);
 e.load.value="0";e.start.onclick();assert.match(e.phase.textContent,/Check load/);assert.equal(run("test"),null);
 e.load.value="30";e.warmup.value="0";e.duration.value="2";
 e.start.onclick();assert.ok(run("test"));assert.match(e.phase.textContent,/Capture:/);
 for(let i=1;i<=66;i++){t=i/30;scene(t*100*2*Math.PI/60);run("frame("+t+","+t+")");tick();}
 assert.equal(e.phase.textContent,"Test complete");assert.ok(Number(e.energy.textContent)>0.7);assert.equal(e.export.disabled,false);
 // Emulate the reported problem: marker disappears for an extended interval,
 // then becomes visible again. Timer must keep running and coverage recover.
 e.duration.value="5";e.start.onclick();assert.ok(run("test"));
 const t0=t;
 for(let i=1;i<=155;i++){
   t=t0+i/30;scene(t*100*2*Math.PI/60,i<20||i>65);
   run("frame("+t+","+t+")");tick();
 }
 assert.match(e.phase.textContent,/Test complete/);
 assert.ok(Number(e.energy.textContent)>.4);
 assert.ok(parseFloat(e.coverage.textContent)>15&&parseFloat(e.coverage.textContent)<95);
 // Force a completely missing marker by resetting the motion lock and
 // showing only the similar stationary room object.
 run("tracker.resetMotion()");e.duration.value="2";e.start.onclick();
 const missingStart=t;
 for(let i=1;i<=66;i++){t=missingStart+i/30;scene(0,false);run("frame("+t+","+t+")");tick();}
 assert.match(e.phase.textContent,/No valid measurement/);
 assert.equal(e.energy.textContent,"—");assert.equal(e.coverage.textContent,"0.0%");
 e.manual.onclick();e.start.onclick();assert.ok(run("test"));
 const manualStart=t;for(let i=1;i<=22;i++){t=manualStart+i/10;tick();}
 assert.equal(e.phase.textContent,"Test complete");assert.ok(Math.abs(Number(e.energy.textContent)-.93)<.15);
 console.log("UI workflow checks passed: hub-only start, invalid dot, dark marker, reselect, invalid settings, camera capture, long-loss recovery, no-data display and manual capture.");
})().catch(e=>{console.error(e);process.exitCode=1;});
