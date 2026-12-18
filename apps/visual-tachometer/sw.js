const CACHE="kidwind-visual-tachometer-v0.1.1";
const FILES=["./index.html","./style.css","./model.js","./app.js","./manifest.webmanifest","./icon.svg"];
self.addEventListener("install",e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(FILES)).then(()=>self.skipWaiting())));
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith("kidwind-visual-tachometer-")&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener("fetch",e=>{if(e.request.method!=="GET"||!e.request.url.startsWith(self.registration.scope))return;e.respondWith(caches.open(CACHE).then(async c=>{if(e.request.mode==="navigate"){try{return await fetch(e.request);}catch{return (await c.match(e.request))||(await c.match("./index.html"));}}return (await c.match(e.request))||fetch(e.request);}));});
