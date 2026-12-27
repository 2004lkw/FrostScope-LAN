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
// Each navigation resets the settling period. A redirect or a slow splash
// screen must never win a race with the destination's first paint.
async function settledScreenshot(page,nav,pending,deadline){
  let signature,stableSince;
  while(Date.now()<deadline&&!nav.failed){
    await page.waitForTimeout(140);
    if(nav.loading||pending.size)continue;
    const generation=nav.generation;
    let state;
    try{
      state=await page.evaluate(()=>{
        if(!document.body||document.readyState!=="complete"||document.fonts.status==="loading")return null;
        for(const tag of document.querySelectorAll("meta[http-equiv]")){
          if(tag.httpEquiv.toLowerCase()!=="refresh")continue;
          const match=tag.content.match(/^\s*[\d.]+\s*;\s*(?:url\s*=\s*)?(.+)$/i);
          if(match){
            const to=new URL(match[1].trim().replace(/^['"]|['"]$/g,""),document.baseURI);
            if(to.href!==location.href)return null;
          }
        }
        const text=document.body.innerText.trim().replace(/\s+/g," ");
        const visible=el=>{
          const r=el.getBoundingClientRect();
          if(!r.width||!r.height||r.bottom<=0||r.right<=0||r.top>=innerHeight||r.left>=innerWidth)return false;
          const style=getComputedStyle(el);
          return style.visibility!=="hidden"&&style.opacity!=="0";
        };
        const controls=Array.from(document.querySelectorAll("input,select,button,textarea")).filter(visible);
        const media=Array.from(document.querySelectorAll("img,svg,canvas,video")).filter(visible);
        const login=controls.some(el=>el.matches("input[type=password],input[autocomplete=username]"));
        if(!login&&/^(?:redirecting|loading|please wait|initializing|starting|connecting|checking your browser)\b.{0,100}$/i.test(text))return null;
        if(!controls.length&&!text&&!media.some(m=>m.tagName!=="IMG"||m.naturalWidth))return null;
        if(media.some(m=>m.tagName==="IMG"&&!m.complete))return null;
        return {login,layout:[text.length,controls.length,media.length,document.body.scrollHeight,document.body.childElementCount]};
      });
    }catch(e){
      // A full-page navigation destroys the old execution context.
      if(page.isClosed())throw e;
      signature=null;
      continue;
    }
    if(!state||generation!==nav.generation||nav.loading||pending.size){signature=null;continue}
    const current=[generation,...state.layout].join("/");
    if(current!==signature){signature=current;stableSince=Date.now()}
    if(Date.now()-nav.committed<(state.login?1800:3300)||Date.now()-stableSince<900||
       Date.now()-nav.activity<800)continue;
    if(new URL(page.url()).origin!==nav.origin)throw Error("Unexpected document");
    let png;
    try{
      png=await page.screenshot({type:"png",animations:"disabled",timeout:4500});
    }catch(e){
      if(nav.generation!==generation)continue;
      throw e;
    }
    if(nav.generation===generation&&!nav.loading&&!nav.failed&&!pending.size&&Date.now()-nav.activity>=800)
      return png;
  }
  return null;
}

// Intercept at Chromium's request boundary so each hop of a real HTTP
// redirect, meta refresh or script navigation is separately authorized.
// The isolated process never connects to the device or submits a form.
async function capture(client,url,pending,navigation){
  const initial=new URL(url);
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
    const session=await context.newCDPSession(page);
    await session.send("Page.enable");
    const frame=(await session.send("Page.getFrameTree")).frameTree.frame.id;
    const nav={origin:initial.origin,loading:true,failed:false,documents:0,generation:0,committed:0,activity:0};
    page.on("framenavigated",f=>{
      if(f!==page.mainFrame())return;
      nav.generation++;
      nav.loading=false;
      nav.committed=Date.now();
    });
    session.on("Page.frameRequestedNavigation",event=>{
      if(event.frameId===frame&&event.reason?.startsWith("formSubmission"))nav.failed=true;
    });
    session.on("Fetch.requestPaused",async event=>{
      const {requestId,request,frameId,resourceType}=event;
      const kind=resourceType.toLowerCase(),doc=kind==="document"&&frameId===frame;
      const deny=()=>{
        if(doc)nav.failed=true;
        return session.send("Fetch.failRequest",{requestId,errorReason:"BlockedByClient"}).catch(()=>{});
      };
      try{
        if(client.destroyed||nav.failed||request.method!=="GET"||frameId!==frame||
          request.url.length>2048||serial>=90||
          !["document","script","stylesheet","font","image","fetch","xhr"].includes(kind))return deny();
        const target=new URL(request.url);
        if(!["http:","https:"].includes(target.protocol)||target.hostname!==initial.hostname||
            target.username||target.password||(!doc&&target.origin!==nav.origin))return deny();
        target.hash="";
        if(doc){
          if(nav.documents===0?target.href!==url:!navigation)return deny();
          nav.documents++;
          nav.loading=true;
          nav.generation++;
        }else if(!nav.documents)return deny();
        const id=++serial;
        const reply=await new Promise(resolve=>{
          pending.set(id,resolve);
          client.write(JSON.stringify({id,get:target.href,kind,navigation})+"\n");
        });
        if(!reply||client.destroyed)return deny();
        nav.activity=Date.now();
        if(doc&&navigation&&reply.redirect){
          await session.send("Fetch.fulfillRequest",{requestId,responseCode:reply.status,
            responseHeaders:[{name:"Location",value:reply.redirect}],body:""});
          return;
        }
        if(!reply.data)return deny();
        if(doc)nav.origin=target.origin;
        await session.send("Fetch.fulfillRequest",{requestId,responseCode:200,
          responseHeaders:[{name:"Content-Type",value:reply.mime}],body:reply.data});
      }catch{await deny()}
    });
    await session.send("Fetch.enable",{patterns:[{urlPattern:"*"}]});
    try{
      await page.goto(url,{waitUntil:"commit",timeout:17000});
    }catch(e){
      if(nav.documents<2&&!nav.failed)throw e;
    }
    const png=await settledScreenshot(page,nav,pending,deadline);
    if(!png){
      if(!client.destroyed)client.end(JSON.stringify({error:nav.failed?"navigation":"empty"})+"\n");
      return;
    }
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
        if(request.ping)return client.end(JSON.stringify({ready:true,version,navigation:true})+"\n");
        if(busy)return client.end('{"error":"busy"}\n');
        if(!/^https?:\/\//.test(request.url))return client.destroy();
        started=busy=true;
        capture(client,request.url,pending,request.navigation===true).catch(()=>{busy=false;client.destroy()});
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
