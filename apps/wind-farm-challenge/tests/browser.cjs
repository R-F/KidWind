// Run with Playwright installed and a fresh synthetic database. Uses local Chromium.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");

(async()=>{
  const url=process.env.WIND_TEST_URL||"http://localhost:18001";
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,args:["--no-sandbox"]});
  const errors=[];
  async function page(width,height){
    const context=await browser.newContext({viewport:{width,height}});
    const page=await context.newPage();
    page.on("pageerror",error=>errors.push(error.message));
    return page;
  }
  try {
    const host=await page(1440,900);
    const student=await page(1366,768);
    const display=await page(1366,768);
    const click=(p,name)=>p.getByRole("button",{name,exact:true}).click();
    const heading=(p,name)=>p.getByRole("heading",{name,exact:true}).waitFor();
    let cancelNextDialog=false;
    host.on("dialog",dialog=>{
      if(cancelNextDialog){cancelNextDialog=false;return dialog.dismiss();}
      return dialog.accept();
    });
    await host.goto(url+"/host");
    await host.getByLabel("Password").fill(process.env.WIND_HOST_PASSWORD);
    await click(host,"Sign in");
    await host.getByLabel("Teams").fill("1");
    await click(host,"Create room");
    await heading(host,"Lobby");
    const pin=await host.locator("section strong").first().textContent();
    await student.goto(url);
    await student.getByLabel("Name or nickname").fill("Browser Fixture");
    await student.getByLabel("Room PIN").fill(pin);
    await click(student,"Join");
    await heading(student,"Waiting for team assignment");
    await click(host,"Confirm attendance and assign / reshuffle");
    await click(host,"Open naming");
    await student.getByLabel("Company name").fill("Browser Breeze");
    await click(student,"Suggest a name");
    await click(student,"Vote");
    await host.getByText("Company 1 · 1 active",{exact:true}).click();
    await click(host,"Resolve name");
    await click(host,"Start tutorial");
    await heading(student,"Practice with a separate budget");
    assert.equal(await student.getByRole("button",{name:/skip practice/}).count(),0);
    await click(host,"Open round / skip practice");
    const studentMap=student.getByRole("group",{name:"Agricultural Valley site map"});
    assert.equal(await studentMap.locator("image").getAttribute("href"),"/static/maps/agriculture.webp");
    await student.getByRole("link",{name:"North Pasture",exact:true}).focus();
    await student.keyboard.press("Enter");
    assert.equal(await student.evaluate(()=>document.activeElement.id),"s01");
    await student.getByLabel("Turbines at North Pasture").fill("3");
    await click(student,"Save draft and calculate");
    await student.getByText("$645,000",{exact:true}).waitFor();
    await student.reload();
    assert.equal(await student.getByLabel("Turbines at North Pasture").inputValue(),"3");
    await click(student,"Publish proposal");
    await click(student,"Vote");
    await student.getByText("Ready by unanimous vote").waitFor();
    await click(host,"Close round");
    await click(host,"Open checkpoint");
    await host.getByText("Global events",{exact:true}).click();
    const eventPicker=host.getByLabel("Event",{exact:true});
    await eventPicker.selectOption("news-08");
    await click(host,"Preview event");
    await heading(host,"Barge shortage preview");
    await host.getByText("No eligible sites on this map match the event’s target (marine).").waitFor();
    assert.equal(await eventPicker.inputValue(),"news-08");
    await eventPicker.selectOption("news-01");
    assert.equal(await host.getByRole("button",{name:"Apply event",exact:true}).count(),0);
    await click(host,"Preview event");
    await click(host,"Apply event");
    await heading(student,"Steel shortage");
    const checkpointMap=student.getByRole("img",{name:"Agricultural Valley site map"});
    assert.equal(await checkpointMap.locator("image").getAttribute("href"),"/static/maps/agriculture.webp");
    await eventPicker.selectOption("news-02");
    await click(host,"Preview event");
    await heading(host,"Factory expansion preview");
    await host.getByText("Event limit reached for this round").waitFor();
    assert.equal(await host.getByRole("button",{name:"Apply event",exact:true}).count(),0);
    await host.getByText("Projector controls",{exact:true}).click();
    await host.getByLabel("Content",{exact:true}).selectOption("news");
    await click(host,"Update projector");
    await display.goto(url+"/display");
    await heading(display,"Steel shortage");
    assert.equal(await display.getByText("Browser Fixture").count(),0);
    const projectorMap=display.getByRole("img",{name:"Agricultural Valley site map"});
    await projectorMap.waitFor();
    assert.equal(await projectorMap.locator("image").getAttribute("href"),"/static/maps/agriculture.webp");
    assert.equal(await projectorMap.locator(".map-marker").count(),16);
    assert.equal(await projectorMap.locator(".route").count(),0);
    const landscape=await display.request.get(url+"/static/maps/agriculture.webp");
    assert.equal(landscape.status(),200);
    assert.equal(landscape.headers()["content-type"],"image/webp");
    assert.equal(await display.locator("#app > section").last().getByRole("heading").textContent(),"Round 1");

    await host.getByText("Browser Breeze · Ready",{exact:true}).evaluate(summary=>{summary.parentElement.open=true;});
    await host.getByText("Facilitate a community hearing",{exact:true}).click();
    await host.getByText(/Suggested roles: Farmer/).waitFor();
    await click(host,"Activate hearing");
    await host.getByText("North Pasture: hearing approval required").first().waitFor();
    await click(host,"Record hearing outcome");
    await host.waitForFunction(()=>state.teams[0].hearings.s01.decision==="approve");
    await host.getByText("North Pasture: hearing approval required").first().waitFor({state:"detached"});
    assert.equal(await host.evaluate(()=>state.teams[0].ready),true);
    const hearingForm=host.locator("form").filter({has:host.getByRole("button",{name:"Activate hearing",exact:true})});
    await hearingForm.getByLabel("Site",{exact:true}).selectOption("s07");
    await hearingForm.getByLabel("Optional custom scenario").fill("A class field trip found nesting birds along the canal.");
    await click(host,"Activate hearing");
    await host.waitForFunction(()=>state.teams[0].hearings.s07?.decision==="pending");

    const content=host.getByLabel("Content",{exact:true});
    await content.selectOption("hearings");
    await content.focus();
    const current=(await (await host.request.get(url+"/api/state/host")).json()).revision;
    const change=await host.request.post(url+"/api/action/host",{
      headers:{origin:url},
      data:{action:"challenge",data:{text:"New live classroom prompt"},revision:current,id:"browser-live-update-01"}
    });
    assert.equal(change.status(),200);
    await host.waitForFunction(revision=>state.revision>revision,current);
    assert.equal(await content.inputValue(),"hearings");
    await host.locator("header").click();
    await host.getByLabel("Verbal pitch or question").waitFor({state:"attached"});
    await host.waitForFunction(()=>document.querySelector('input[name="text"]').value==="New live classroom prompt");
    assert.equal(await content.inputValue(),"hearings");
    await click(host,"Update projector");
    const hearingCards=display.getByRole("article");
    await hearingCards.nth(1).waitFor();
    assert.match(await hearingCards.first().getByRole("heading",{level:3}).textContent(),/Canal Crossing/);
    assert.match(await hearingCards.first().textContent(),/class field trip found nesting birds/);
    assert.equal(await hearingCards.first().locator("figcaption").textContent(),"Wildlife habitat");
    assert.equal(await hearingCards.nth(1).locator("figcaption").textContent(),"Farm access");

    await click(host,"End game");
    await heading(display,"Final results");
    await click(host,"Archive winners and purge room");
    await heading(host,"Results archived");
    await host.getByText("Hall of Fame",{exact:true}).click();
    await click(host,"Load winning records");
    await host.getByRole("button",{name:"Delete record",exact:true}).waitFor();
    cancelNextDialog=true;
    await click(host,"Clear Hall of Fame");
    assert.equal(await host.getByRole("button",{name:"Delete record",exact:true}).count(),1);
    await click(host,"Clear Hall of Fame");
    await host.getByText("Deleted 1 Hall of Fame record.").waitFor();
    assert.equal(await host.getByRole("button",{name:"Delete record",exact:true}).count(),0);
    assert.deepEqual(errors,[]);
    console.log("Chromium 1366×768 student: join, naming, tutorial, keyboard map, draft refresh, vote, event, projector map and round footer, hearing prompts and ordering, live dropdown stability, archive PASS");
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
