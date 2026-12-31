import {inflateSync} from "node:zlib";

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
        const interactive=login||controls.length>0||Array.from(document.querySelectorAll("a[href]")).some(visible);
        return {login,interactive,layout:[text.length,controls.length,media.length,document.body.scrollHeight,document.body.childElementCount]};
      });
    }catch(e){
      // A full-page navigation destroys the old execution context.
      if(page.isClosed())throw e;
      signature=null;
      continue;
    }
    if(!state||generation!==nav.generation||nav.loading||pending.size||(nav.loginShell&&!state.interactive)){
      signature=null;continue;
    }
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
export async function capture(chromium,client,url,pending,navigation){
  const initial=new URL(url);
  const deadline=Date.now()+26000;
  let browser,serial=0,finished=false;
  // Closing Chromium is asynchronous. A page can still request assets after
  // socket.end() has started, while socket.destroyed is still false.
  const writable=()=>!finished&&client.writable&&!client.writableEnded&&!client.destroyed;
  const finish=reply=>{
    if(!writable())return;
    finished=true;
    client.end(JSON.stringify(reply)+"\n");
  };
  const stop=()=>{finished=true;if(browser)browser.close().catch(()=>{})};
  client.once("close",stop);
  try{
    browser=await chromium.launch({executablePath:"/usr/bin/chromium",headless:true,timeout:12000});
    if(!writable())return;
    const context=await browser.newContext({viewport:{width:1280,height:800},deviceScaleFactor:1,
      acceptDownloads:false,serviceWorkers:"block",reducedMotion:"reduce",locale:"en-US"});
    const page=await context.newPage();
    page.on("dialog",dialog=>dialog.dismiss().catch(()=>{}));
    page.on("popup",popup=>popup.close().catch(()=>{}));
    const session=await context.newCDPSession(page);
    await session.send("Page.enable");
    const frame=(await session.send("Page.getFrameTree")).frameTree.frame.id;
    const nav={origin:initial.origin,loading:true,failed:false,documents:0,generation:0,committed:0,activity:0};
    // Login redirects often load the same versioned bundles a second time.
    // Only reuse files already approved for this exact URL in this capture.
    const assets=new Map();
    let cachedBytes=0;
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
      if(!writable())return;
      const {requestId,request,frameId,resourceType}=event;
      const kind=resourceType.toLowerCase(),doc=kind==="document"&&frameId===frame;
      const deny=()=>{
        if(doc)nav.failed=true;
        return session.send("Fetch.failRequest",{requestId,errorReason:"BlockedByClient"}).catch(()=>{});
      };
      try{
        if(nav.failed||request.method!=="GET"||frameId!==frame||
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
        const reusable=["script","stylesheet","font"].includes(kind)&&!target.search&&
          /[a-f0-9]{8,64}\.(?:m?js|css|woff2?)$/i.test(target.pathname);
        const key=kind+" "+target.href;
        const cached=reusable&&assets.get(key);
        const reply=cached||await new Promise(resolve=>{
          pending.set(id,resolve);
          client.write(JSON.stringify({id,get:target.href,kind,navigation,deflate:true})+"\n");
        });
        if(!writable())return;
        if(!reply)return deny();
        // A denied background poll cannot keep an otherwise settled login busy.
        // The broker can relay a real anonymous status without user data or cookies.
        if(reply.statusOnly===true&&["xhr","fetch"].includes(kind)&&[204,401,403,404].includes(reply.status)){
          await session.send("Fetch.fulfillRequest",{requestId,responseCode:reply.status,responseHeaders:[]});
          return;
        }
        if(doc&&navigation&&reply.redirect){
          await session.send("Fetch.fulfillRequest",{requestId,responseCode:reply.status,
            responseHeaders:[{name:"Location",value:reply.redirect}],body:""});
          return;
        }
        if(!reply.data)return deny();
        const body=reply.deflated?
          inflateSync(Buffer.from(reply.data,"base64"),{maxOutputLength:16*1024*1024}).toString("base64"):reply.data;
        if(reusable&&!cached&&reply.status===200&&cachedBytes+body.length<=24*1024*1024){
          assets.set(key,{mime:reply.mime,data:body});
          cachedBytes+=body.length;
        }
        nav.activity=Date.now();
        if(doc){nav.origin=target.origin;nav.loginShell=reply.loginShell===true}
        const status=doc&&[400,404].includes(reply.status)?reply.status:200;
        await session.send("Fetch.fulfillRequest",{requestId,responseCode:status,
          responseHeaders:[{name:"Content-Type",value:reply.mime}],body});
      }catch{await deny()}
    });
    await session.send("Fetch.enable",{patterns:[{urlPattern:"*"}]});
    try{
      await page.goto(url,{waitUntil:"commit",timeout:17000});
    }catch(e){
      if(nav.documents<2&&!nav.failed)throw e;
    }
    const png=await settledScreenshot(page,nav,pending,deadline);
    if(!png)return finish({error:nav.failed?"navigation":"empty"});
    if(png.length>3*1024*1024)throw Error("Image too large");
    finish({image:png.toString("base64")});
  }catch{
    finish({error:"render"});
  }finally{
    finished=true;
    client.removeListener("close",stop);
    if(browser)await browser.close().catch(()=>{});
  }
}
