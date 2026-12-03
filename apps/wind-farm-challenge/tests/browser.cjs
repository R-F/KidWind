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
    host.on("dialog",dialog=>dialog.accept());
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
    await click(host,"Preview event");
    await click(host,"Apply event");
    await heading(student,"Steel shortage");
    await host.getByText("Projector controls",{exact:true}).click();
    await host.getByLabel("Content",{exact:true}).selectOption("news");
    await click(host,"Update projector");
    await display.goto(url+"/display");
    await heading(display,"Steel shortage");
    assert.equal(await display.getByText("Browser Fixture").count(),0);
    await click(host,"End game");
    await heading(display,"Final results");
    await click(host,"Archive winners and purge room");
    await heading(host,"Results archived");
    assert.deepEqual(errors,[]);
    console.log("Chromium 1366×768 student: join, naming, tutorial, keyboard map, draft refresh, vote, event, projector, archive PASS");
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
