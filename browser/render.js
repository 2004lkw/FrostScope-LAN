"use strict";
// Networkless renderer. The only transport is a Unix socket shared with the dashboard.
// No remote debugging port, persistent profile, mounted inventory or direct network access.
const {chromium}=require("playwright-core");
const fs=require("node:fs");
const net=require("node:net");
const readline=require("node:readline");
const os=require("node:os");
const version=require("./package.json").version;
const socketPath="/run/frostscope/browser.sock";
if(Object.values(os.networkInterfaces()).flat().some(i=>!i.internal)){
  throw Error("This service requires network_mode: none");
}
let busy=false;
// Dynamic logins can paint an empty app shell long before their controls.
// Wait for visible content and a quiet interval, bounded even for live charts.
async function waitForContent(page,pending,deadline){
  let signature,stableSince,ready=false;
  const started=Date.now();
  while(Date.now()<deadline){
    const state=await page.evaluate(()=>{
      if(!document.body)return null;
      const text=document.body.innerText.trim().replace(/\s+/g," ");
      const isVisible=el=>{
        const rect=el.getBoundingClientRect();
        if(!rect.width||!rect.height||rect.bottom<=0||rect.right<=0||
            rect.top>=innerHeight||rect.left>=innerWidth)return false;
        const style=getComputedStyle(el);
        return style.visibility!=="hidden"&&style.opacity!=="0";
      };
      const controls=Array.from(document.querySelectorAll("input,select,button,textarea")).filter(isVisible).length;
      const media=Array.from(document.querySelectorAll("img,svg,canvas,video")).filter(isVisible);
      if(!controls&&/^(?:loading|please wait|initializing|starting|connecting)[\s.!…]*$/i.test(text))return null;
      if(!controls&&!text&&!media.some(m=>m.tagName!=="IMG"||m.naturalWidth))return null;
      return {
        layout:[text.length,controls,media.length,document.body.scrollHeight,document.body.childElementCount],
        loading:document.fonts.status==="loading"||media.some(m=>m.tagName==="IMG"&&!m.complete)
      };
    });
    ready=!!state&&!state.loading&&!pending.size;
    const current=ready?state.layout.join("/"):null;
    if(current!==signature){signature=current;stableSince=Date.now()}
    if(ready&&Date.now()-started>=1800&&Date.now()-stableSince>=850)return true;
    await page.waitForTimeout(150);
  }
  return ready;
}

async function capture(client,url,pending){
  const origin=new URL(url).origin;
  const deadline=Date.now()+26000;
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
    if(!await waitForContent(page,pending,Math.min(deadline,Date.now()+10000))){
      if(!client.destroyed)client.end('{"error":"empty"}\n');
      return;
    }
    // History API changes are in-page navigation. A second document request
    // is still denied by the route handler above.
    if(new URL(page.url()).origin!==origin)throw Error("Unexpected navigation");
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
        if(request.ping)return client.end(JSON.stringify({ready:true,version})+"\n");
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
