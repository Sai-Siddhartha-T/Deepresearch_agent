import { expect, test } from "@playwright/test";

test("stopping a web run aborts the request and allows a new question", async ({ page }) => {
  await page.route("**/api/research", async route => {
    if (route.request().postDataJSON().query === "First question") return;
    await route.fulfill({ contentType: "text/event-stream",
      body: 'data: {"type":"report","markdown":"Finished second run","report":{"query":"Second question"}}\n\n' });
  });
  await page.goto("/");
  const prompt = page.locator(".composer textarea");
  await prompt.fill("First question");
  const started = page.waitForRequest("**/api/research");
  await page.locator(".launch").click();
  await started;
  const aborted = page.waitForEvent("requestfailed", request => request.url().endsWith("/api/research"));
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await aborted;
  await expect(prompt).toHaveValue("First question");
  await prompt.fill("Second question");
  await page.locator(".launch").click();
  await expect(page.getByText("Finished second run", {exact:true}).first()).toBeVisible();
});

test("retry resumes a partial upload without recreating the project or first file", async ({page}) => {
  let projects = 0;
  const uploads: string[] = [];
  await page.route("**/api/workspace/projects", route => {
    projects++;
    return route.fulfill({json:{id:"p", name:"Test project"}});
  });
  await page.route("**/api/workspace/projects/p", route => route.fulfill({json:{folders:[], documents:[]}}));
  await page.route("**/api/workspace/projects/p/documents", route => {
    const name = /filename="([^"]+)"/.exec(route.request().postDataBuffer()!.toString())![1];
    uploads.push(name);
    return uploads.length === 2
      ? route.fulfill({status:503,json:{detail:"Temporary upload error"}})
      : route.fulfill({json:{id:name,status:"ready"}});
  });
  await page.goto("/");
  await page.getByLabel("Choose source files from your computer").setInputFiles(
    ["first.txt","second.txt","third.txt"].map(name => ({name,mimeType:"text/plain",buffer:Buffer.from(name)})));
  await page.getByRole("button",{name:"Retry failed upload"}).click();
  await expect(page.locator(".attached-source")).toHaveCount(3);
  expect(uploads).toEqual(["first.txt","second.txt","second.txt","third.txt"]);
  expect(projects).toBe(1);
});

test("claim review and map select the cited report paragraph", async ({page})=>{
  const claim="The trial produced 90 tonnes.";
  const analysis={version:1,provider:"local evidence rules",delta:[],reviews:[
    {claimId:"C1",claim,line:3,sources:["S1"],quote:claim,status:"verified",opposingSources:[],criticNote:"One source."}
  ]};
  await page.route("**/api/research", route=>route.fulfill({contentType:"text/event-stream",
    body:"data: "+JSON.stringify({type:"report",markdown:"# Trial\n\n- "+claim,
      report:{query:"Trial",analysis,sources:[{id:"S1",title:"Audit",url:"https://example.org",domain:"example.org",tier:"primary",fetched:true}]}})+"\n\n"}));
  await page.goto("/");
  await page.locator(".composer textarea").fill("Trial");
  await page.locator(".launch").click();
  await page.getByText("Claim Review · 1").click();
  await expect(page.getByText("One source.")).toBeVisible();
  await expect(page.getByText("No comparable file and web findings found.")).toBeVisible();
  await page.getByRole("button",{name:"Source Map"}).click();
  await page.locator(".react-flow__node").filter({hasText:"Audit"}).click();
  await expect(page.locator("li.claim-highlight")).toContainText(claim);
});

test("floating widgets follow typing and remain separated on mobile", async ({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  const canvas=page.locator(".cosmic-scene-layer canvas");
  await expect(canvas).toBeVisible({timeout:30000});
  expect(await canvas.evaluate(element=>{
    const r=element.getBoundingClientRect();return [r.width,r.height];
  })).toEqual([390,844]);
  const deck=page.locator(".floating-widgets");
  await expect(deck).toHaveAttribute("data-status","idle");
  await page.locator(".composer textarea").fill("Orbital optics");
  await expect(deck).toHaveAttribute("data-status","typing");
  await expect(deck).toHaveAttribute("data-status","idle",{timeout:3000});
  const boxes=await deck.locator(".floating-widget").evaluateAll(nodes=>nodes.map(node=>{
    const r=node.getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right};
  }));
  expect(boxes).toHaveLength(3);
  expect(boxes[0].bottom).toBeLessThanOrEqual(boxes[1].top);
  expect(boxes[1].bottom).toBeLessThanOrEqual(boxes[2].top);
  for (const box of boxes) {
    expect(box.left).toBeGreaterThanOrEqual(0);
    expect(box.right).toBeLessThanOrEqual(390);
  }
});
