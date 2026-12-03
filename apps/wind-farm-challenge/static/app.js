"use strict";
const role = location.pathname === "/host" ? "host" : location.pathname === "/display" ? "display" : "student";
const root = document.querySelector("#app");
const notice = document.querySelector("#notice");
document.querySelector("#role").textContent = {host:"Host controls",student:"Student workspace",display:"Classroom display"}[role];
let state, catalog, connection, reconnectTimer, offset = 0, draft, draftKey, hall, preview;
let busy = false;
let hostUpdatePending = false;
let hostPointerDown = false;
const hostFieldDefaults = new WeakMap();
const hostEditing = () => hostPointerDown ||
  (root.contains(document.activeElement) && document.activeElement.matches("input,textarea,select"));
if (role==="display") document.querySelector("#timer").hidden=true;
const dollars = value => new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0}).format(value);
const phaseNames = {idle:"Set up a room",join:"Join the challenge",lobby:"Lobby",naming:"Name your company",tutorial:"Practice round",
  round:"Design and vote",review:"Review proposals",checkpoint:"Checkpoint",final:"Final debrief",complete:"Results archived"};
const clone = value => JSON.parse(JSON.stringify(value));
const node = (tag, value, ...children) => {
  const el = document.createElement(tag);
  if (value !== null) el.textContent = value;
  el.append(...children.flat().filter(x => x !== null && x !== undefined && x !== false));
  return el;
};
function title(text, sub) {
  const row = node("div",null,node("h1",text),sub && node("p",sub));
  row.className="hero";
  return row;
}
function section(text,...children) { return node("section",null,node("h2",text),...children); }
function details(text,...children) { return node("details",null,node("summary",text),...children); }
function input(type,name,value="",extra={}) { return Object.assign(node("input",null),{type,name,value,...extra}); }
function select(name, options, selected) {
  const el=node("select",null,...options.map(([key,text])=>Object.assign(node("option",text),{value:key})));
  el.name=name;
  if(selected!==undefined)el.value=selected;
  return el;
}
function field(text,el) {el.setAttribute("aria-label",text);return node("label",null,text,el);}
function button(text,fn,secondary=false) {
  const el=Object.assign(node("button",text),{type:"button",className:secondary?"secondary":""});
  el.addEventListener("click",()=>run(fn));
  return el;
}
function form(text,fields,fn) {
  const el=node("form",null,...fields,Object.assign(node("button",text),{type:"submit"}));
  el.addEventListener("submit",event=>{
    event.preventDefault();
    const data=Object.fromEntries(new FormData(el));
    el.querySelectorAll("input[type=checkbox]").forEach(item=>{data[item.name]=item.checked;});
    run(()=>fn(data,el));
  });
  return el;
}
function link(text,href) {return Object.assign(node("a",text),{href});}
function table(headers,rows) {
  const el=node("div",null,node("table",null,node("thead",null,node("tr",null,...headers.map(x=>Object.assign(node("th",x),{scope:"col"})))),
    node("tbody",null,...rows.map(row=>node("tr",null,...row.map(x=>x instanceof Node?node("td",null,x):node("td",x)))))));
  el.className="table";
  return el;
}
async function request(path,method="GET",data) {
  const res=await fetch(path,{method,headers:{"Content-Type":"application/json"},body:data===undefined?undefined:JSON.stringify(data)});
  const reply=await res.json();
  if (!res.ok) {
    if(reply.state) update(reply.state,false,true);
    const error=new Error(reply.detail || "Request failed");
    error.status=res.status;
    throw error;
  }
  return reply;
}
async function run(fn) {
  if(busy)return;
  busy=true;
  notice.textContent="";
  try {await fn();} catch(error){notice.textContent=error.message;} finally{busy=false;}
}
async function act(action,data={},confirmText="") {
  if(confirmText && !window.confirm(confirmText))return;
  const cryptoBytes=crypto.getRandomValues(new Uint8Array(18));
  const id=Array.from(cryptoBytes,n=>n.toString(16).padStart(2,"0")).join("");
  const reply=await request("/api/action/"+role,"POST",{action,data,id,revision:state.revision});
  if(reply.state)update(reply.state,action==="copy");
  return reply;
}
function update(next,resetDraft=false,background=false) {
  if(next.now) offset=next.now-Date.now()/1000;
  const key=[next.identity,next.team?.id,next.round].join("/");
  if(resetDraft || key!==draftKey || !draft) {draft=clone(next.draft||{});draftKey=key;}
  const revision=state?.revision;
  const focused=root.contains(document.activeElement) && ["INPUT","TEXTAREA","SELECT"].includes(document.activeElement.tagName);
  const previous=state;
  if(role==="host" && previous?.pin!==next.pin)preview=undefined;
  state=next;
  if(role==="host" && background && previous?.phase===next.phase){
    const comparable = ({now, ...data}) => JSON.stringify(data);
    if(comparable(previous)===comparable(next))return;
    if(hostEditing()){hostUpdatePending=true;return;}
    render(true);
    return;
  }
  if (focused && revision===next.revision && !resetDraft) return;
  if(focused && !resetDraft && !busy) {
    root.addEventListener("focusout",()=>setTimeout(()=>{if(!root.contains(document.activeElement))render();},0),{once:true});
    return;
  }
  render();
}
function connect() {
  if(connection && connection.readyState<=1)return;
  const scheme=location.protocol==="https:"?"wss:":"ws:";
  connection=new WebSocket(scheme+"//"+location.host+"/ws/"+role);
  connection.onmessage=event=>update(JSON.parse(event.data),false,true);
  connection.onclose=()=>{
    clearTimeout(reconnectTimer);
    if (state?.phase==="join" || state?.phase==="login") return;
    reconnectTimer=setTimeout(async()=>{
      try { await refresh(); } catch { connect(); }
    },1300);
  };
}
async function refresh() {
  try {
    const next=await request("/api/state/"+role);
    if(role==="host" && !catalog) catalog=await request("/api/catalog");
    update(next,false,!!state);
    if(next.phase!=="join")connect();
  } catch(error) {
    if(role==="host" && error.status===401){update({phase:"login"});return;}
    throw error;
  }
}
function clock() {
  const value=state?.deadline ? state.deadline-(Date.now()/1000+offset) : state?.remaining;
  const timer=document.querySelector(role==="display"?"#round-timer":"#timer");
  if(!timer)return;
  const text=(state?.phase==="round" || state?.phase==="review") && value!=null
    ? [Math.floor(Math.max(0,Math.ceil(value))/60),String(Math.max(0,Math.ceil(value))%60).padStart(2,"0")].join(":")
      +(state.deadline?"":" · paused") : "";
  if(timer.textContent!==text)timer.textContent=text;
}
setInterval(clock,300);
function scoreView(s) {
  if(!s)return node("p","No official proposal yet.");
  const stats=node("div",null,...Object.entries({"Turbines":s.count,"Gross points":s.gross,"Wake loss":s.loss,
    "Net points":s.net,"Available funds":dollars(s.funds),"Plan cost":dollars(s.cost),"Sunk costs":dollars(s.sunk),
    "Pending study costs":dollars(Object.values(s.new_studies).reduce((a,b)=>a+b,0)),"Reserve":dollars(s.reserve)})
    .map(([key,value])=>node("div",null,node("strong",value),key)));
  stats.className="stats";
  return node("div",null,stats,...s.errors.concat(s.pending).map(x=>Object.assign(node("p",x),{className:"warning"})));
}
function breakdown(s,map) {
  if(!s?.sites.length || !map)return null;
  return details("Site breakdown",table(["Site","Purchase","Installation","Interconnection","Route","Mitigation","Gross / net","Potential / effective approval"],
    s.sites.map(row=>[map.sites.find(x=>x.id===row.site)?.name||row.site,...Object.values(row.parts).map(dollars),
      row.gross+" / "+row.net,row.potential+" / "+row.effective])));
}
function mapView(map, interactive=true) {
  const svg=(tag,attrs)=>{const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,v));return el;};
  const terrain=landscapeFor(map);
  const image=svg("svg",{viewBox:"0 0 580 386",role:interactive?"group":"img","aria-label":map.name+" site map",
    class:terrain?"site-map illustrated-map":"site-map"});
  const [x,y]=terrain?.substation||map.substation;
  if(terrain){
    image.append(svg("image",{href:"/static/maps/"+map.id+".webp",width:580,height:386,preserveAspectRatio:"none"}));
    const compass=svg("g",{transform:"translate(550 32)",class:"map-compass","aria-hidden":"true"});
    const north=svg("text",{y:-8,"text-anchor":"middle"});
    north.textContent="N";
    compass.append(north,svg("path",{d:"M0 0 L-5 15 L0 12 L5 15 Z"}));
    image.append(compass);
  }else{
    for(const site of map.sites)image.append(svg("line",{x1:x,y1:y,x2:site.x,y2:site.y,class:"route"}));
  }
  const station=svg("g",{transform:"translate("+x+" "+y+")",class:"map-substation","aria-hidden":"true"});
  const stationLabel=svg("text",{y:19,"text-anchor":"middle",class:"map-label"});
  stationLabel.textContent="Substation";
  station.append(svg("rect",{x:-7,y:-7,width:14,height:14,rx:2}),stationLabel);
  image.append(station);
  for(const site of map.sites){
    const [siteX,siteY]=terrain?.sites[site.id]||[site.x,site.y];
    const target=interactive?svg("a",{href:"#"+site.id,"aria-label":site.name+(site.restriction?", restricted":"")}):svg("g",{});
    const marker=svg("g",{transform:"translate("+siteX+" "+siteY+")",class:site.restriction?"map-marker restricted":"map-marker"});
    marker.append(svg("circle",{r:9}));
    const mark=svg("text",{y:3.3,"text-anchor":"middle",class:"map-number"});
    mark.textContent=site.restriction?"×":site.id.slice(1);
    const label=svg("text",{y:20,"text-anchor":"middle",class:"map-label"});
    label.textContent=site.name;
    marker.append(mark,label);
    target.append(marker);
    if(interactive)target.addEventListener("click",e=>{e.preventDefault();document.getElementById(site.id)?.focus();});
    image.append(target);
  }
  return image;
}
function mapLegend(map){
  return "Square: substation · ×: restricted site"+(landscapeFor(map)?
    " · Illustrated terrain is schematic.":" · Dashed lines: possible connection routes.");
}
function planning() {
  const map=state.scenario, team=state.team, canEdit=state.phase==="round" && state.active;
  function entry(site) {
    return draft[site.id] ||= {count:0,measures:[]};
  }
  const rows=map.sites.map(site=>{
    const meta=node("div",null,Object.assign(node("strong",site.name),{id:site.id,tabIndex:-1}),
      node("div",site.terrain+" · "+site.distance+" km · capacity "+site.capacity),
      node("div",site.restriction||site.concern));
    const data=node("div",null,node("div",dollars(site.install)+" installation · "+site.energy+" points each"),
      node("div","Wake sensitivity "+site.wake+"% · approval "+site.approval+" − "+site.sensitivity+" per turbine · threshold "+site.threshold));
    const n=input("number",site.id,draft[site.id]?.count||0,{min:0,max:100,step:1,disabled:!canEdit||!!site.restriction});
    n.addEventListener("input",()=>{entry(site).count=Number(n.value);});
    const measures=site.measures.map(m=>{
      const required=site.required.includes(m.id), hearing=!!team.hearings[site.id];
      const check=input("checkbox",m.id,"",{checked:draft[site.id]?.measures.includes(m.id)||false,
        disabled:!canEdit||(!required&&!state.settings.approval&&!hearing)});
      check.addEventListener("change",()=>{
        const set=new Set(entry(site).measures);
        if(check.checked)set.add(m.id);else set.delete(m.id);
        entry(site).measures=[...set];
      });
      return field(m.name+" · "+dollars(m.cost)+" · +"+m.approval+(required?" · required":"")+
        (m.study&&state.settings.studies?" · nonrefundable study":""),check);
    });
    return [meta,data,field("Turbines at "+site.name,n),node("div",null,...measures)];
  });
  return section(map.name,node("p",map.description),mapView(map),node("p",mapLegend(map)+" Select a site to jump to its details."),
    node("p",dollars(map.purchase)+" purchase per turbine · "+dollars(map.connection)+" grid fee per turbine · "+dollars(map.transmission)+" per route kilometer"),
    table(["Location","Fictional conditions","Build","Mitigation"],rows),
    scoreView(state.draft_score),breakdown(state.draft_score,map),
    canEdit&&node("div",null,button("Save draft and calculate",()=>act("draft",{plan:draft})),
      " ",button("Publish proposal",()=>act("publish",{plan:draft}),true)));
}
function tutorial() {
  return section("Practice with a separate budget",node("p","Imagine a site with a $150,000 turbine, $25,000 installation, $15,000 connection per turbine and a 3 km route at $25,000/km."),
    details("Try the cost for three turbines",node("p","Three turbines cost $570,000 and share one $75,000 route. Total cost is $645,000.")),
    details("Try the wake calculation",node("p","At 100 points per turbine and 10% wake sensitivity, three turbines produce 290 net points. The first two produce 100 each and the third produces 90.")),
    node("p","Talk through the trade-offs with your team. Wait for the host to open the first scored round."));
}
function bulletin(event) {
  if(!event)return null;
  return section(event.title,node("p",event.narrative),event.field&&node("p",
    [event.field,{add:"add",mul:"multiply by",set:"set to"}[event.op],event.value+(event.op==="mul"?"%":""),
      event.terrain||"all applicable locations",event.duration?event.duration+" round(s)":"cumulative"].join(" · ")));
}
function ranking(rows,winners) {
  if(!rows)return null;
  return section(winners?"Final results":"Standings",winners?.length===0&&node("p","No team has an eligible winning proposal. The host can reopen the round."),
    table(["Company","Energy points","Reserve","Status"],rows.map(r=>[r.name,r.net,dollars(r.reserve),
      winners?.includes(r.team)?"Winner":r.status])));
}
function studentView() {
  if(state.phase==="join")return [title(state.finished?"The game has finished":"Join the challenge"),
    section("Join your classroom",
      form("Join",[field("Name or nickname",input("text","name","",{required:true,maxLength:32})),
        field("Room PIN",input("text","pin","",{required:true,inputMode:"numeric",pattern:"[0-9]{6}"}))],joinRoom),
      details("Recover your identity",form("Recover",[field("Code from your host",input("text","recovery","",{required:true}))],joinRoom)))];
  const team=state.team;
  const pieces=[title(team?.name||phaseNames[state.phase],state.identity+" · "+phaseNames[state.phase]+" · Round "+state.round),
    bulletin(state.bulletin),state.challenge&&section("Investor or knowledge challenge",node("p",state.challenge)),
    ranking(state.results||state.standings,state.winners)];
  if(!team)return pieces.concat(section("Waiting for team assignment",node("p","Stay on this page until the host places you on a team.")));
  if(!state.active)pieces.push(section("Membership paused",node("p","Ask the host to restore your attendance.")));
  if(state.phase==="naming"){
    pieces.push(section("Company names",team.named?node("p","Name confirmed: "+team.name):
      form("Suggest a name",[field("Company name",input("text","name","",{required:true,maxLength:38}))],x=>act("name",x)),
      table(["Name","Votes","Ballot"],team.names.map(n=>[n.name,n.votes,button(team.own_name_vote===n.id?"Selected":"Vote",()=>act("name_vote",{choice:n.id}))]))));
  }
  if(state.phase==="tutorial")pieces.push(tutorial());
  if(state.phase==="round")pieces.push(planning());
  if(state.scenario && ["review","checkpoint","final"].includes(state.phase)){
    pieces.push(section(state.scenario.name,mapView(state.scenario,false),node("p",mapLegend(state.scenario))));
  }
  if(["round","review","checkpoint","final"].includes(state.phase)){
    pieces.push(section("Official team proposal",scoreView(team.official?.score),breakdown(team.official?.score,state.scenario),
      team.official&&state.phase==="round"&&button("Copy official plan",()=>act("copy",{choice:"official"})),
      state.phase==="final"&&node("p","For your verbal debrief, explain your site choices, spending, wake losses and response to community concerns.")));
    const canVote=state.active&&(state.phase==="round"||state.phase==="review"&&team.runoff&&!team.resolved);
    const readiness=team.ready?(state.phase==="round"?"Ready by unanimous vote":"Official proposal ready"):
      team.official?.score.pending.length && state.phase!=="round"?"Awaiting hearing approval for the official proposal":
      state.phase==="round"?team.quorum+" active members · discuss the plans before voting":team.quorum+" active members";
    pieces.push(section("Team proposals",node("p",readiness),
      table(["Proposal","Energy","Reserve","Votes","Actions"],team.proposals.map(p=>[p.author,p.score.net,dollars(p.score.reserve),p.votes,
        node("div",null,details("Compare",scoreView(p.score),breakdown(p.score,state.scenario)),
          state.phase==="round"&&button("Copy",()=>act("copy",{choice:p.id}),true)," ",
          canVote&&p.score.selectable&&(!team.runoff||team.runoff.includes(p.id))&&
            button(team.own_vote===p.id?"Selected":"Vote",()=>act("vote",{choice:p.id}))) ])),
      canVote&&team.own_vote&&button("Withdraw my vote",()=>act("vote",{choice:null}),true)));
    pieces.push(details("World conditions and event history",
      node("p",state.difficulty+" · wake "+(state.settings.wake?"on":"off")+" · continuous approval "+(state.settings.approval?"on":"off")+
        " · nonrefundable studies "+(state.settings.studies?"on":"off")),
      ...state.events.map(e=>node("p",e.event.title+" · round "+e.round+
        (e.reversed?" · reversed":e.expires?" · expires entering round "+e.expires:" · cumulative")))));
    pieces.push(details("Hearings and funding",
      ...Object.entries(team.hearings).filter(([id])=>draft[id]?.count || team.official?.plan[id] ||
        team.proposals.some(proposal=>proposal.own && proposal.plan[id]))
        .map(([id,h])=>node("p",state.scenario.sites.find(s=>s.id===id).name+" · "+h.concern)),
      ...team.awards.map(a=>node("p",dollars(a.amount)+" · "+a.reason))));
  }
  return pieces;
}
async function joinRoom(data) {
  const reply=await request("/api/join","POST",data);
  update(reply,true);
  connect();
}
function hostSetup(){
  const maps=catalog.maps;
  const map=select("scenario",maps.map(x=>[x.id,x.name+" v"+x.version]));
  const budget=input("number","budget",maps[0].budget,{required:true,min:1,max:100000000});
  map.addEventListener("change",()=>{budget.value=maps.find(x=>x.id===map.value).budget;});
  const preset=select("difficulty",Object.keys(catalog.presets).map(x=>[x,x]));
  const overrides=Object.assign(node("textarea",""),{name:"settings",placeholder:'{"studies": true, "event_limit": 2}'});
  return section("Create a room",form("Create room",[field("Map",map),field("Difficulty",preset),field("Starting budget",budget),
    field("Teams",input("number","team_count",2,{min:1,max:12,required:true})),
    field("Round seconds",input("number","seconds",300,{min:0,max:7200,required:true})),
    field("Optional class label",input("text","class_label","",{maxLength:60})),
    field("Optional mechanic overrides (JSON)",overrides)],x=>act("create",{...x,budget:Number(x.budget),team_count:Number(x.team_count),
      seconds:Number(x.seconds),settings:x.settings.trim()?JSON.parse(x.settings):{}})));
}
function eventPanel() {
  if(!["round","checkpoint"].includes(state.phase))return null;
  const picker=select("event",state.event_library.map(e=>[e.id,e.title]),preview?.data.event);
  const repeat=input("checkbox","repeat","",{checked:!!preview?.data.repeat});
  const summary=node("div",null);
  summary.setAttribute("aria-live","polite");
  function updatePreview(){
    summary.replaceChildren();
    if(!preview || picker.value!==preview.data.event || repeat.checked!==preview.data.repeat)return;
    const {result,data,revision}=preview;
    const event=state.event_library.find(item=>item.id===data.event);
    if(!event)return;
    if(revision!==state.revision){
      summary.append(node("p","Room conditions changed. Preview "+event.title+" again."));
      return;
    }
    summary.append(node("h3",event.title+" preview"),node("p",event.narrative),
      ...result.changes.map(x=>node("p",x.site+": "+x.before+" → "+x.after)));
    if(result.no_effect)summary.append(node("p",result.no_effect));
    for(const message of result.blockers)summary.append(node("p",message));
    if(result.uncertain.length)summary.append(node("p","Feasibility uncertain: "+result.uncertain.join(", ")));
    if(!result.blockers.length)summary.append(button(result.uncertain.length?"Override and apply":"Apply event",
      ()=>act("event",{...data,override:result.uncertain.length>0},"Apply "+event.title+"?")));
  }
  picker.addEventListener("change",updatePreview);
  repeat.addEventListener("change",updatePreview);
  updatePreview();
  return details("Global events",form("Preview event",[field("Event",picker),
    field("Intentional repeat",repeat)],async data=>{
      const revision=state.revision;
      preview={data,result:await act("preview",data),revision};
      render(true);
    }),summary,
    ...state.events.map(e=>node("p",null,e.event.title+" · round "+e.round+(e.expires?" · expires entering round "+e.expires:"")+
      (e.reversed?" · reversed":"")," ",!e.reversed&&e.event.field!=="funding"&&button("Reverse",()=>act("reverse",{instance:e.id},"Withdraw this modifier?"),true))));
}
function roomHearings(){
  if(!["round","checkpoint","review"].includes(state.phase))return null;
  const sites=state.scenario.sites.filter(site=>!site.restriction);
  if(!sites.length)return null;
  const sitePicker=select("site",sites.map(site=>[site.id,site.name]));
  const scenario=Object.assign(node("textarea",""),{name:"scenario",maxLength:800,rows:3});
  const prompts=node("div",null);
  function updatePrompts(){
    const site=sites.find(item=>item.id===sitePicker.value);
    const topic=hearingTopic(site.terrain);
    prompts.replaceChildren(node("p",topic.situation),node("p","Suggested roles: "+topic.roles),
      node("ul",null,...topic.questions.map(question=>node("li",question))));
  }
  sitePicker.addEventListener("change",updatePrompts);
  updatePrompts();
  const active=Object.entries(state.hearings).sort(([,a],[,b])=>b.opened_revision-a.opened_revision);
  return details("Facilitate a community hearing",
    node("p","Activate once for everyone. Only designs using the site need approval, and each team receives its own outcome."),
    form("Activate hearing",[
      field("Site",sitePicker),field("Optional concern",input("text","concern","",{maxLength:150})),
      field("Optional custom scenario",scenario),prompts
    ],data=>act("hearing",data,state.hearings[data.site]?
      "Replace the hearing at this site for all teams? Previous outcomes will reset.":
      "Activate this site hearing for all teams using the site?")),
    active.length>0 && details("Active site hearings",...active.map(([id,hearing])=>{
      const site=sites.find(item=>item.id===id);
      return node("div",null,node("h3",site.name),node("p",hearing.scenario||hearingTopic(site.terrain).situation));
    })));
}
function hostTeam(t) {
  const phase=state.phase;
  const controls=[];
  if(phase==="naming"&&!t.named)controls.push(form("Resolve name",[
    field("Host tie selection",select("choice",[["","Apply ballot result"],...t.names.map(n=>[n.id,n.name+" ("+n.votes+")"])])),
    field("Fallback when no candidates",input("text","name"))],x=>act("resolve_name",{...x,team:t.id})));
  if(phase==="review"&&!t.resolved)controls.push(form("Resolve ballot",[
    field("Host selection when needed",select("choice",[["","Apply ballot result"],...t.proposals.filter(p=>!t.runoff||t.runoff.includes(p.id)).map(p=>[p.id,p.author]) ])),
    field("Retain previous plan provisionally",input("checkbox","provisional"))],
    x=>act("resolve",{...x,team:t.id},"Confirm this team resolution?")));
  if(["round","checkpoint","review"].includes(phase)){
    const hearings=Object.entries(t.hearings).filter(([id])=>t.official?.plan[id] ||
      t.proposals.some(proposal=>proposal.plan[id])).sort(([,a],[,b])=>(b.opened_revision||0)-(a.opened_revision||0));
    if(hearings.length){
      const sitePicker=select("site",hearings.map(([id])=>[id,state.scenario.sites.find(s=>s.id===id).name]));
      const proposalPicker=select("choice",[]);
      proposalPicker.required=true;
      function updateHearingOptions(){
        const candidates=[
          ["official","Official proposal",t.official?.plan],
          ...t.proposals.map(p=>[p.id,"Published proposal by "+p.author,p.plan])
        ];
        const options=new Map();
        for(const [id,label,plan] of candidates){
          const site=plan?.[sitePicker.value];
          if(!site)continue;
          const design=JSON.stringify([site.count,site.measures]);
          if(options.has(design))continue;
          const measures=state.scenario.sites.find(s=>s.id===sitePicker.value).measures;
          const mitigation=measures.filter(m=>site.measures.includes(m.id)).map(m=>m.name).join(", ");
          const count=site.count+(site.count===1?" turbine":" turbines");
          options.set(design,[id,label+" · "+count+(mitigation?" · "+mitigation:"")]);
        }
        const choices=[...options.values()];
        if(choices.length!==1)choices.unshift(["",choices.length?"Choose the design presented":"No proposal develops this site"]);
        proposalPicker.replaceChildren(...select("choice",choices).options);
      }
      sitePicker.addEventListener("change",updateHearingOptions);
      updateHearingOptions();
      controls.push(details("Activated hearing scenarios",...hearings.map(([id,hearing])=>{
        const site=state.scenario.sites.find(item=>item.id===id);
        return node("div",null,node("h3",site.name),node("p",hearing.scenario||hearingTopic(site.terrain).situation));
      })),form("Record hearing outcome",[
        field("Site",sitePicker),field("Proposal",proposalPicker),
        field("Outcome",select("decision",[["approve","Approve"],["revise","Revise"],["reject","Reject"]]))],
        x=>act("hearing_decision",{...x,team:t.id},"Record this outcome?")));
    }
  }
  return Object.assign(details(t.name+" · "+(t.ready?"Ready":t.official?.score.pending.length?"Hearing approval pending":t.resolved?"Resolved":t.quorum+" active"),
    t.runoff&&node("p","Runoff: ask students to discuss and vote again."),
    scoreView(t.official?.score),breakdown(t.official?.score,state.scenario),
    table(["Proposal","Votes","Score and validation"],t.proposals.map(p=>[p.author,p.votes,scoreView(p.score)])),...controls),{id:"host-team-"+t.id});
}
function hallPanel() {
  const filters=[field("Map ID",input("text","map_id")),field("Difficulty",select("difficulty",[["","Any"],...Object.keys(catalog.presets).map(p=>[p,p])])),
    field("Starting budget",input("number","budget")),field("Added funds",input("number","funding")),
    field("From",input("date","since")),field("Through",input("date","until"))];
  return details("Hall of Fame",node("p","Free Play records reflect different maps, events and funding conditions."),
    form("Load winning records",filters,async data=>{
      const query=new URLSearchParams(Object.entries(data).filter(([,v])=>v!==""));
      hall={query,rows:await request("/api/hall?"+query)};render();
      [...root.querySelectorAll("details")].find(x=>x.firstChild.textContent==="Hall of Fame").open=true;
    }),button("Clear Hall of Fame",async()=>{
      if(!confirm("Permanently delete all Hall of Fame records, including records outside the current filters?"))return;
      const {deleted}=await request("/api/hall","DELETE");
      if(hall)hall.rows=[];
      render(true);
      notice.textContent=deleted===0?"The Hall of Fame is already empty.":
        "Deleted "+deleted+" Hall of Fame "+(deleted===1?"record.":"records.");
    },true),hall&&node("div",null,link("Export JSON","/api/hall?format=download&"+hall.query)," · ",
      link("Export CSV","/api/hall?format=csv&"+hall.query),
      table(["Date","Company","Participants","Map","Energy","Actions"],hall.rows.map(r=>[r.date,r.company,r.participants.join(", "),
        r.scenario.name,r.score.net,button("Delete record",async()=>{
          if(!confirm("Permanently delete this winning record?"))return;
          await request("/api/hall/"+r.id,"DELETE");hall.rows=hall.rows.filter(x=>x.id!==r.id);render();
          [...root.querySelectorAll("details")].find(x=>x.firstChild.textContent==="Hall of Fame").open=true;
        },true)]))));
}
function editors(){
  function editor(title,rows,action){
    const choices=select("source",rows.map(r=>[r.id,r.name||r.title]));
    const area=Object.assign(node("textarea",JSON.stringify(rows[0],null,2)),{name:"json",required:true});
    choices.addEventListener("change",()=>{area.value=JSON.stringify(rows.find(x=>x.id===choices.value),null,2);});
    return Object.assign(details(title,node("p","Choose a source and use a custom ID to save a reusable variant. Active rooms keep their snapshots."),
      form("Validate and save",[field("Source",choices),field("Editable JSON",area)],async x=>{
        const item=await act(action,JSON.parse(x.json));catalog=await request("/api/catalog");
        notice.textContent="Saved "+(item.name||item.title);render();
      })),{id:"host-"+action});
  }
  return details("Scenario and event editors",editor("Map and financial values",catalog.maps,"save_scenario"),
    editor("Event fields and modifiers",catalog.events,"save_event"));
}
function hostView(){
  if(state.phase==="login")return [title("Host sign-in"),section("Host password",form("Sign in",[
    field("Password",input("password","password","",{required:true,autocomplete:"current-password"}))],async data=>{
      await request("/api/login","POST",data);await refresh();
    }))];
  if(state.phase==="idle"||state.phase==="complete")return [title(phaseNames[state.phase]),ranking(state.results,state.winners),hostSetup(),hallPanel(),editors()];
  const phase=state.phase;
  const primary=[];
  const command=(text,action,data={},confirmation="")=>button(text,()=>act(action,data,confirmation));
  if(phase==="lobby")primary.push(form("Confirm attendance and assign / reshuffle",[
    field("Team count",input("number","count",state.team_count,{required:true,min:1,max:12}))],
    x=>act("assign",{count:Number(x.count)},"Assign active students to teams?")),command("Open naming","naming"));
  if(phase==="naming")primary.push(command("Start tutorial","tutorial"));
  if(phase==="tutorial")primary.push(command("Open round / skip practice","open"));
  if(phase==="round")primary.push(command(state.deadline?"Pause timer":"Resume timer",state.deadline?"pause":"resume"),
    command("Close round","close",{},"Freeze ordinary proposal edits and review the ballots?"));
  if(["round","review"].includes(phase))primary.push(form("Extend timer",[
    field("Extra seconds",input("number","seconds",60,{min:1,max:7200,required:true}))],x=>act("extend",{seconds:Number(x.seconds)})));
  if(phase==="review")primary.push(command("Open checkpoint","checkpoint"));
  if(phase==="checkpoint")primary.push(command("Open next round","open"),command("End game","end",{},"Evaluate final official proposals?"));
  if(["review","checkpoint","final"].includes(phase))primary.push(command("Reopen round","reopen",{},"Clear round votes and reopen planning?"));
  if(phase==="final"&&state.winners.length)primary.push(command("Archive winners and purge room","finalize",{},"Permanently remove active identities, votes and losing plans after debrief?"));
  const attendance=details("Attendance and recovery",table(["Student","Team","Status","Actions"],state.players.map(p=>[
    p.name,p.team||"Unassigned",(p.connected?"Connected":"Disconnected")+(p.active?"":" · inactive"),
    node("div",null,command(p.active?"Mark absent":"Restore attendance","active",{player:p.id,active:!p.active}),
      " ",button("Issue recovery code",async()=>{
        const reply=await act("recover",{player:p.id},"Replace this student's existing recovery credential?");
        if(reply)window.prompt("Share privately with "+p.name,reply.recovery);
      },true),
      phase==="lobby"&&state.teams.length>0&&Object.assign(form("Move",[field("Move to",select("team",state.teams.map(t=>[t.id,t.name])))],
        x=>act("move",{...x,player:p.id})),{id:"host-move-"+p.id})) ])));
  return [title(phaseNames[phase],"Round "+state.round+" · "+state.scenario.name+" · "+state.difficulty),
    section("Classroom connection",node("p",null,link(state.url,state.url)," · PIN ",node("strong",state.pin)," · ",link("Open projector view","/display")),
      node("p",state.readiness.ready+" of "+state.readiness.total+" teams ready"),node("div",null,...primary)),
    ranking(state.results||state.standings,state.winners),bulletin(state.bulletin),attendance,
    roomHearings(),...state.teams.map(hostTeam),eventPanel(),
    details("Projector controls",form("Update projector",[field("Content",select("view",["overview","news","hearings","challenge","standings","results"].map(x=>[x,x]),state.display)),
      field("Reveal standings",input("checkbox","standings","",{checked:!!state.standings})),
      field("Reveal designs during final debrief",input("checkbox","designs","",{checked:!!state.designs}))],x=>act("display",x))),
    ["round","review","checkpoint"].includes(phase)&&details("Funding and challenges",
      form("Announce challenge",[field("Verbal pitch or question",input("text","text",state.challenge,{maxLength:350}))],x=>act("challenge",x)),
      form("Issue funding",[field("Recipients (select one or more)",Object.assign(select("teams",state.teams.map(t=>[t.id,t.name])),{multiple:true,required:true})),
        field("Amount",input("number","amount","",{required:true,min:1,max:100000000})),
        field("Reason",input("text","reason","",{required:true,maxLength:150}))],
        (x,el)=>act("fund",{amount:Number(x.amount),reason:x.reason,teams:new FormData(el).getAll("teams")},"Issue this funding?"))),
    hallPanel(),editors(),details("Room maintenance",command("Delete abandoned room","delete_room",{},"Permanently delete this active room?"))];
}
function displayView(){
  const result=[title(state.phase==="idle"?"Waiting for the host":phaseNames[state.phase],
    state.pin?"Join at "+state.url+" · PIN "+state.pin:null)];
  const objective={lobby:"Join with your nickname and wait for team assignment.",naming:"Suggest and vote on a company name.",
    round:"Compare costs, wake and site impacts. Discuss and vote on a plan.",review:"Check your ballot. If your company has a runoff, discuss and vote again.",
    checkpoint:"Review the latest conditions before the next round.",final:"Explain your design choices and trade-offs."}[state.phase];
  const map=state.map&&section(state.map.name,mapView(state.map,false),
    node("p",mapLegend(state.map)));
  if(state.display!=="hearings")result.push(map);
  if(state.display==="news")result.push(bulletin(state.bulletin));
  if(state.display==="challenge")result.push(section("Class challenge",node("p",state.challenge||"Wait for instructions from the host.")));
  if(state.display==="hearings")result.push(Object.assign(node("div",null,map,section("Community hearings",
    ...(state.hearings?.length?state.hearings.map(hearingCard):[node("p","No hearings have been activated.")]))),
    {className:"hearing-display"}));
  if(state.phase==="tutorial")result.push(tutorial());
  result.push(ranking(state.results||state.standings,state.winners));
  if(state.designs)result.push(...state.designs.map(x=>section(x.name,scoreView(x.official?.score),
    ...Object.entries(x.official?.plan||{}).map(([id,p])=>node("p",id+" · "+p.count+" turbines · "+p.measures.join(", "))))));
  if(state.readiness)result.push(Object.assign(section(state.round?"Round "+state.round:"Classroom status",
    objective&&node("p",objective),node("p",state.readiness.ready+" of "+state.readiness.total+" teams ready"),
    Object.assign(node("p",""),{id:"round-timer"})),{className:"round-status"}));
  return result;
}
function hearingCard(hearing){
  const topic=hearingTopic(hearing.terrain);
  const graphic=Object.assign(node("span",topic.graphic),{className:"hearing-icon"});
  graphic.setAttribute("aria-hidden","true");
  const figure=node("figure",null,graphic,node("figcaption",topic.caption));
  return Object.assign(node("article",null,figure,node("div",null,
    node("h3",hearing.site),node("p",hearing.concern),
    node("p",hearing.teams.length?"Using this site: "+hearing.teams.join(", "):"Applies to any team that builds here."),
    node("p",hearing.scenario||topic.situation),node("h4","Questions for the company"),
    node("ul",null,...topic.questions.map(question=>node("li",question))),
    hearing.options.length>0&&node("p","Available mitigation: "+hearing.options.join(" · ")))),
    {className:"hearing-card"});
}
function hostFields(){
  return Array.from(root.querySelectorAll("form")).flatMap(form=>{
    const scope=form.closest("[id]")?.id;
    const action=form.querySelector('button[type="submit"]').textContent;
    return Array.from(form.querySelectorAll("select,input:not([type=password]),textarea"),field=>({
      field, key:JSON.stringify([scope,action,field.name])
    }));
  });
}
function fieldValue(field){
  return field.type==="checkbox"?field.checked:field.multiple?
    Array.from(field.selectedOptions,option=>option.value):field.value;
}
function flushHostUpdate(){
  if(!hostUpdatePending)return;
  setTimeout(()=>{
    if(hostUpdatePending && !busy && !hostEditing())render(true);
  },0);
}
if(role==="host"){
  root.addEventListener("focusout",flushHostUpdate);
  root.addEventListener("pointerdown",()=>{hostPointerDown=true;});
  for(const event of ["pointerup","pointercancel","blur"])window.addEventListener(event,()=>{
    hostPointerDown=false;
    flushHostUpdate();
  });
}
function render(preserveHostFields=false){
  if(!state)return;
  hostUpdatePending=false;
  const edits=new Map();
  if(role==="host" && preserveHostFields){
    for(const {field,key} of hostFields()){
      const value=fieldValue(field);
      if(JSON.stringify(value)!==hostFieldDefaults.get(field))edits.set(key,value);
    }
  }
  const detailKey=detail=>JSON.stringify([detail.closest("[id]")?.id,detail.id||detail.firstChild.textContent]);
  const open=new Set(Array.from(root.querySelectorAll("details[open]"),detailKey));
  root.className=role;
  const items=role==="host"?hostView():role==="display"?displayView():studentView();
  root.replaceChildren(...items.filter(Boolean));
  if(role==="host")for(const {field,key} of hostFields()){
    hostFieldDefaults.set(field,JSON.stringify(fieldValue(field)));
    if(!edits.has(key))continue;
    const value=edits.get(key);
    if(field.type==="checkbox")field.checked=value;
    else if(field.multiple)for(const option of field.options)option.selected=value.includes(option.value);
    else if(field.tagName!=="SELECT" || Array.from(field.options).some(option=>option.value===value)){
      field.value=value;
      if(field.tagName==="SELECT")field.dispatchEvent(new Event("change"));
    }
  }
  root.querySelectorAll("details").forEach(el=>{if(open.has(detailKey(el)))el.open=true;});
  clock();
}
run(refresh);
