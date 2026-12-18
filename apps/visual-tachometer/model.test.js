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
