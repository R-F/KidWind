const assert=require("node:assert/strict"),M=require("./model.js");
const near=(a,b,e=1e-6)=>assert.ok(Math.abs(a-b)<e,a+" != "+b);
near(M.R,40.1360544217687);near(M.electrical(100,32,30).power*60,27.90,.04);
assert.equal(M.electrical(0,32,30).power,0);
near(M.electrical(200,32,30).power/M.electrical(100,32,30).power,4);
near(M.angleDelta(3.1,-3.1),.083185307);
assert.equal(M.speed(0,1,.1,450),null);
near(M.speed(0,Math.PI/6,1/30,450),150);
near(M.speed(0,-Math.PI/6,1/30,450),-150);
const a={t:0,power:1,rpm:100,valid:true},b={t:.2,power:3,rpm:200,valid:true};
near(M.integrate(a,b,.05,.15).energy,.2);
assert.equal(M.integrate(a,{...b,valid:false},0,1).covered,0);
const pixels=new Uint8ClampedArray(100*100*4);for(let y=47;y<=53;y++)for(let x=77;x<=83;x++)pixels[(y*100+x)*4]=255;
near(M.detect(pixels,100,100,{x:50,y:50},30,0).angle,0,.1);
assert.equal(M.detect(new Uint8ClampedArray(40000),100,100,{x:50,y:50},30,0),null);
console.log("12 model checks passed");
// A lower-saturation, darker red dot on cardboard (old hue-only test rejected it).
const scene=new Uint8ClampedArray(100*100*4);
for(let i=0;i<scene.length;i+=4){scene[i]=186;scene[i+1]=141;scene[i+2]=101;scene[i+3]=255;}
for(let y=46;y<=54;y++)for(let x=76;x<=84;x++){const i=(y*100+x)*4;scene[i]=145;scene[i+1]=95;scene[i+2]=96;}
const target=M.sampleMarker(scene,100,100,80,50);
assert.ok(target&&target.s<.45);
near(M.detect(scene,100,100,{x:50,y:50},30,target).angle,0,.1);
const gray=new Uint8ClampedArray(100*100*4).fill(100);
assert.equal(M.sampleMarker(gray,100,100,50,50),null);
assert.equal(M.detect(scene,100,100,{x:50,y:50},30,M.sampleMarker(scene,100,100,50,20)),null);
console.log('4 adaptive-marker checks passed');
// Scene with two objects almost exactly the marker color on the same annulus.
// Calibration must use the tapped region, not the centroid of the whole ring.
const W=240,H=240,hub={x:120,y:120},R=75;
const clutter=new Uint8ClampedArray(W*H*4);
function paintDot(x,y,r,rgb){
 for(let j=Math.max(0,Math.floor(y-r));j<=Math.min(H-1,Math.ceil(y+r));j++)
  for(let i=Math.max(0,Math.floor(x-r));i<=Math.min(W-1,Math.ceil(x+r));i++)
   if((i-x)**2+(j-y)**2<=r*r){const at=(j*W+i)*4;clutter.set([...rgb,255],at);}
}
function clutterScene(angle,visible=true){
 for(let i=0;i<clutter.length;i+=4){clutter[i]=176;clutter[i+1]=136;clutter[i+2]=102;clutter[i+3]=255;}
 paintDot(120,195,8,[115,51,48]);
 paintDot(45,120,22,[115,51,48]);
 if(visible)paintDot(hub.x+R*Math.cos(angle),hub.y+R*Math.sin(angle),8,[115,51,48]);
}
clutterScene(0);
const chosen=M.selectMarker(clutter,W,H,hub,195,120,10);
assert.ok(chosen.hit);near(chosen.hit.angle,0,.04);
assert.ok(chosen.profile.area>100&&chosen.profile.area<300);
const locked=M.detect(clutter,W,H,hub,R,chosen.profile,10,{angle:0,gate:.3,weight:1.5,ambiguity:.18});
assert.ok(locked);near(locked.angle,0,.04);
assert.equal(M.detect(clutter,W,H,hub,R,chosen.profile,10,{ambiguity:.4}),null);
let last={angle:0,mt:0,rpm:120};
for(let i=1;i<=15;i++){
 const mt=i/30,angle=mt*120*2*Math.PI/60;
 clutterScene(angle);
 const hit=M.detect(clutter,W,H,hub,R,chosen.profile,10,M.trackingHint(last,mt,450));
 if(hit){near(M.angleDelta(angle,hit.angle),0,.12);last={angle:hit.angle,mt,rpm:120};}
}
assert.ok(last.mt>.4);
assert.equal(M.detect(clutter,W,H,hub,R,chosen.profile,10,M.trackingHint(last,last.mt+.6,450)),null);
clutterScene(0,false);
assert.equal(M.detect(clutter,W,H,hub,R,chosen.profile,10,{angle:0,gate:.4,weight:1.5,ambiguity:.18}),null);
console.log("Connected-component checks passed: local calibration, clutter isolation, ambiguous reacquisition, rotating target, and missing target.");
// Long marker loss must not permanently disable tracking. Require several
// consistent moving observations while stationary red clutter is still present.
const reacq=M.createTracker(0,0);
let valid=[];
for(let i=1;i<=12;i++){
 const t=i/30,a=t*100*2*Math.PI/60;clutterScene(a);
 const r=reacq.update(M.rankCandidates(clutter,W,H,hub,R,chosen.profile,10),t,450);
 if(r.rpm!==null)valid.push(r.rpm);
}
assert.ok(valid.length>=4);
for(let i=13;i<=45;i++){
 const t=i/30;clutterScene(0,false);
 const r=reacq.update(M.rankCandidates(clutter,W,H,hub,R,chosen.profile,10),t,450);
 if(i>16)assert.equal(r.rpm,null,"static clutter must not become a new moving lock");
}
let recovered=[];
for(let i=46;i<=90;i++){
 const t=i/30,a=t*100*2*Math.PI/60;clutterScene(a);
 const r=reacq.update(M.rankCandidates(clutter,W,H,hub,R,chosen.profile,10),t,450);
 if(r.rpm!==null)recovered.push(r.rpm);
}
assert.ok(recovered.length>=10,"must recover after long missing-marker interval");
assert.ok(recovered.filter(r=>Math.abs(r-100)<15).length>=recovered.length*.75);
console.log("Long-loss automatic reacquisition passed:",recovered.length,"valid samples after gap");
// Color smeared towards cardboard is weaker than the original dot.
clutterScene(0,false);
paintDot(195,120,10,[155,108,84]);
const weak=M.rankCandidates(clutter,W,H,hub,R,chosen.profile,10,true);
assert.ok(weak.some(p=>Math.abs(p.c.angle)<.08),"blur-tolerant color match");
console.log("Blurred marker color regression passed.");
