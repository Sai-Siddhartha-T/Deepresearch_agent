import { test,expect } from "@playwright/test";
import {tmpdir} from "node:os";
import {join} from "node:path";
test("desktop scene renders",async({page})=>{
 const errors:string[]=[];page.on("pageerror",e=>errors.push(e.message));page.on("console",m=>{if(m.type()==="error")console.log(m.text().slice(0,200))});
 await page.setViewportSize({width:1440,height:900});await page.goto("/");
 const layer=page.locator(".cosmic-scene-layer");
 const canvas=layer.locator("canvas");
 await expect(canvas).toBeVisible({timeout:30000});
 await expect(layer).toHaveCSS("position","fixed");
 await expect(canvas).toHaveCSS("pointer-events","none");
 expect(await layer.evaluate(element=>{
  const rect=element.getBoundingClientRect();
  return [rect.width,rect.height];
 })).toEqual([1440,900]);
 await page.screenshot({path:join(tmpdir(),"fieldnote-cosmic-check.jpg"),type:"jpeg"});
 expect(errors).toEqual([]);
});

test("CSS quasar fallback appears when WebGL is unavailable",async({page})=>{
 await page.addInitScript(()=>{
  Object.defineProperty(HTMLCanvasElement.prototype,"getContext",{
   configurable:true,
   value:()=>null,
  });
 });
 await page.goto("/");
 await expect(page.locator(".cosmic-scene-layer canvas")).toHaveCount(0);
 const disk=page.locator(".cosmic-fallback-disk");
 await expect(disk).toBeVisible();
 await expect(page.locator(".cosmic-fallback")).toHaveCSS("opacity","1");
});
