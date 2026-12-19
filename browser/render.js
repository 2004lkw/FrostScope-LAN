"use strict";
// Networkless renderer. The only transport is a Unix socket shared with the dashboard.
// No remote debugging port, persistent profile, mounted inventory or direct network access.
const {chromium}=require("playwright-core");
const fs=require("node:fs");
const net=require("node:net");
const readline=require("node:readline");
const os=require("node:os");
const socketPath="/run/frostscope/browser.sock";
if(Object.values(os.networkInterfaces()).flat().some(i=>!i.internal)){
  throw Error("This service requires network_mode: none");
}
let busy=false;
async function capture(client,url,pending){
  const origin=new URL(url).origin;
  let browser,serial=0;
  const stop=()=>{if(browser)browser.close().catch(()=>{})};
  client.once("close",stop);
  try{
    browser=await chromium.launch({executablePath:"/usr/bin/chromium",headless:true,timeout:12000});
    if(client.destroyed)return;
    const context=await browser.newContext({viewport:{width:1280,height:800},deviceScaleFactor:1,
      acceptDownloads:false,serviceWorkers:"block",reducedMotion:"reduce",locale:"en-US"});
    const page=await context.newPage();
    page.on("dialog",dialog=>dialog.dismiss().catch(()=>{}));
    page.on("popup",popup=>popup.close().catch(()=>{}));
    let main=false;
    await context.route("**/*",async route=>{
      const request=route.request(),kind=request.resourceType();
      try{
        if(client.destroyed||request.method()!=="GET"||request.frame()!==page.mainFrame()||
          new URL(request.url()).origin!==origin||request.url().length>2048||
          !["document","script","stylesheet","font","image","fetch","xhr"].includes(kind)||
          kind==="document"&&(main||request.url()!==url)||serial>=90){
          return await route.abort();
        }
        if(kind==="document")main=true;
        const id=++serial;
        const reply=await new Promise(resolve=>{
          pending.set(id,resolve);
          client.write(JSON.stringify({id,get:request.url(),kind})+"\n");
        });
        if(!reply||!reply.data)return await route.abort();
        await route.fulfill({status:200,contentType:reply.mime,body:Buffer.from(reply.data,"base64")});
      }catch{await route.abort().catch(()=>{})}
    });
    await page.goto(url,{waitUntil:"domcontentloaded",timeout:17000});
    await page.waitForLoadState("load",{timeout:3500}).catch(()=>{});
    await page.evaluate(()=>Promise.race([document.fonts.ready.then(()=>true),new Promise(r=>setTimeout(()=>r(false),800))]));
    // Give first-paint hydration a chance after styles, fonts and synchronous scripts.
    await page.waitForFunction(()=>document.body && (document.body.innerText.trim().length ||
      document.querySelector("img,svg,canvas,video") || document.body.scrollHeight>50),null,{timeout:1800}).catch(()=>{});
    await page.waitForTimeout(600);
    if(page.url().split("#")[0]!==url)throw Error("Unexpected navigation");
    const png=await page.screenshot({type:"png",animations:"disabled",timeout:5000});
    if(png.length>3*1024*1024)throw Error("Image too large");
    if(!client.destroyed)client.end(JSON.stringify({image:png.toString("base64")})+"\n");
  }catch{
    if(!client.destroyed)client.end('{"error":"render"}\n');
  }finally{
    client.removeListener("close",stop);
    if(browser)await browser.close().catch(()=>{});
    busy=false;
  }
}
fs.rmSync(socketPath,{force:true});
const server=net.createServer(client=>{
  let started=false;
  const pending=new Map();
  client.setTimeout(35000,()=>client.destroy());
  client.on("error",()=>client.destroy());
  client.once("close",()=>{for(const receive of pending.values())receive(null);pending.clear()});
  const input=readline.createInterface({input:client,crlfDelay:Infinity});
  input.on("line",line=>{
    try{
      const request=JSON.parse(line);
      if(!started){
        if(request.ping)return client.end('{"ready":true}\n');
        if(busy)return client.end('{"error":"busy"}\n');
        if(!/^https?:\/\//.test(request.url))return client.destroy();
        started=busy=true;
        capture(client,request.url,pending).catch(()=>{busy=false;client.destroy()});
      }else{
        const receive=pending.get(request.id);
        if(!receive)return client.destroy();
        pending.delete(request.id);
        receive(request);
      }
    }catch{client.destroy()}
  });
});
server.listen(socketPath,()=>{fs.chmodSync(socketPath,0o600);console.log("FrostScope browser ready")});
