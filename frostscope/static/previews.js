"use strict";

let previewKey=0,previewLeave;
const canCapture=()=>db.settings.previews && db.settings.screenshot_mode!=="off" && db.browser;
const shotURL=(s,v)=>`/api/sites/${s.id}/screenshot?t=${v}`;
const delayPreview=ms=>new Promise(resolve=>setTimeout(resolve,ms));

const browserGuide="https://github.com/2004lkw/FrostScope-LAN/blob/main/docs/installation.md#website-screenshots";
function previewSettings(c){
  const connected=db.browser?`Browser connected${db.browserVersion?" · v"+esc(db.browserVersion):""}`:"Browser unavailable";
  const legacy=db.browserVersion==="0.6.0";
  return `${toggle("previews","Website previews","Show previews on hover and on the website details page. Turning this off clears saved previews.")}
    <div class="shotOptions"><div class="row wrap"><span class="pill ${db.browser?"online":""}">${connected}</span>
    ${!db.browser||legacy?`<a href="${browserGuide}" target="_blank" rel="noopener noreferrer">${legacy?"Update screenshot browser":"Install screenshot browser"} ↗</a>`:""}</div>
    <div class="pair"><label>Screenshots<select name="screenshot_mode">
      ${opt("hover","Capture on hover",c.screenshot_mode)}${opt("manual","Approve per site",c.screenshot_mode)}${opt("off","Excerpts only",c.screenshot_mode)}
    </select></label>
    <label>Refresh every (hours)<input type="number" min="0" max="720" name="screenshot_hours" value="${c.screenshot_hours}" required></label></div>
    ${toggle("screenshot_auto_trust","Auto-trust certificates","Skip HTTPS certificate verification for all automatic and manual browser captures. Enable only on a trusted network.")}
    <small>Set 0 for manual refresh. Uploaded screenshots stay until replaced or removed. Excerpts only clears all images.</small></div>`;
}

function textPreview(doc){
  if(!doc)return "";
  const content=document.createElement("template");
  content.innerHTML=doc;
  const text=content.content.textContent.replace(/\s+/g," ").trim();
  return text?`<div class="shotText"><b>Text excerpt</b><p>${esc(text.slice(0,440))}${text.length>440?"…":""}</p></div>`:"";
}

function pictureStatus(s,p){
  if(p.busy)return p.captured?"Refreshing screenshot…":"Rendering screenshot…";
  if(p.blocked)return "Screenshots disabled for this site";
  if(p.error)return p.error;
  if(p.captured)return "";
  if(db.settings.screenshot_mode==="off")return "Screenshots are off";
  if(!p.allowed)return "This address is outside the allowed preview scope.";
  if(!p.browser)return "Screenshot browser unavailable. You can upload an image in the site preview.";
  if(s.state!=="online")return "Offline · No saved screenshot";
  if(!p.eligible)return `HTTP ${s.landing_code||s.code||"unknown"} · No browser capture available`;
  return "Ready to capture";
}

function picture(s,p,compact=false){
  const image=p.captured?`<button class="shotImage" type="button" data-do="shot-open" data-id="${s.id}" aria-label="Enlarge screenshot">
    <img src="${shotURL(s,p.captured)}" alt="${esc(nameOf(s))}"><span>${icon("open",14)} Enlarge</span></button>`:
    p.busy||p.blocked?"":textPreview(p.excerpt);
  const status=pictureStatus(s,p);
  const tools=compact||!p.allowed||p.busy?"":`<div class="row wrap shotTools">
    ${p.eligible?btn("shot-refresh",p.captured?"Refresh screenshot":"Capture screenshot","sync","",s.id):""}
    ${p.blocked?"":btn("shot-upload",p.uploaded?"Replace screenshot":"Upload screenshot","upload","",s.id)}
    ${p.uploaded?btn("shot-remove","Remove upload",null,"quiet",s.id):""}
    ${btn(p.blocked?"shot-allow":"shot-block",p.blocked?"Allow screenshots":"Disable for this site",null,"quiet",s.id)}</div>`;
  const source=p.uploaded?"Uploaded":p.error||s.state!=="online"?"Last successful capture":"Captured by Chromium";
  return `${image}${p.captured?`<small class="shotDate">${source} · ${esc(date(p.captured))}</small>`:""}
    ${status?`<small role="status" class="${p.error?"missing":""}">${esc(status)}</small>`:""}${tools}`;
}

async function loadPicture(s,box,action,check,after){
  let path="sites/"+s.id+"/preview", data=action;
  for(let i=0;i<50;i++){
    const p=await api(path,data);
    if(!box.isConnected || !check())return;
    if(!i||!p.busy){
      box.dataset.captured=p.captured||"";
      box.innerHTML=picture(s,p,box.id==="hoverPicture");
      after?.();
    }
    if(!p.busy)return;
    await delayPreview(800);
    if(!box.isConnected || !check())return;
    data=undefined;
  }
}

function hidePreview(){
  clearTimeout(tipTimer);clearTimeout(previewLeave);previewKey++;
  $("#tip").hidden=true;
  $("#tip").replaceChildren();
}
async function showPreview(link){
  const s=find(link.dataset.site);
  if(!s||!db.settings.previews||!link.isConnected||$("#modal").open)return;
  const key=++previewKey,tip=$("#tip");
  tip.innerHTML=`<div class="section"><strong>${esc(nameOf(s))}</strong>${badge(s)}</div>
    ${s.label?`<small class="named">${esc(s.label)}</small>`:""}<div id="hoverPicture" class="shotBox"></div>
    <div class="mono">${esc(addressOf(s))} · HTTP ${statusOf(s)}${s.latency!=null?` · ${s.latency} ms`:""}</div>
    ${reverseLabel(s)}<small>Last seen ${esc(date(s.last))}</small>`;
  const active=()=>key===previewKey&&link.isConnected;
  await loadPicture(s,$("#hoverPicture"),canCapture()?{}:undefined,active,()=>{
    tip.hidden=false;
    const b=link.getBoundingClientRect();
    tip.style.left=Math.max(8,Math.min(b.left,innerWidth-tip.offsetWidth-12))+"px";
    tip.style.top=Math.max(8,b.bottom+tip.offsetHeight+8<innerHeight?b.bottom+5:b.top-tip.offsetHeight-5)+"px";
  });
}
for(const name of ["pointerover","focusin"])document.addEventListener(name,e=>{
  const a=e.target.closest?.("a[data-site]");
  if(!a||a.contains(e.relatedTarget)||e.pointerType==="touch"||
     (name==="focusin"&&!a.matches(":focus-visible")))return;
  hidePreview();tipTimer=setTimeout(()=>showPreview(a).catch(hidePreview),400);
});
for(const name of ["pointerout","focusout"])document.addEventListener(name,e=>{
  const a=e.target.closest?.("a[data-site]");
  if(a&&!a.contains(e.relatedTarget)){
    clearTimeout(tipTimer);clearTimeout(previewLeave);
    previewLeave=setTimeout(hidePreview,240);
  }
});
document.addEventListener("DOMContentLoaded",()=>{
  $("#tip").addEventListener("pointerenter",()=>clearTimeout(previewLeave));
  $("#tip").addEventListener("pointerleave",hidePreview);
});
document.addEventListener("keydown",e=>{if(e.key==="Escape")hidePreview()});
window.addEventListener("scroll",e=>{if(!$("#tip").contains(e.target))hidePreview()},true);

function loadDetailPicture(){
  const box=$("#detailPicture");
  if(box){
    const site=find(box.dataset.id);
    loadPicture(site,box,canCapture()?{}:undefined,()=>box.isConnected).catch(problem);
  }
}
// Scale and review locally. Send only pixels after confirmation, never file
// metadata or an image from the user's clipboard without a deliberate action.
function chooseScreenshot(s,box){
  const input=document.createElement("input");
  input.type="file";
  input.accept="image/png,image/jpeg,image/webp";
  input.onchange=async()=>{
    const file=input.files[0];
    if(!file)return;
    try{
      if(!["image/png","image/jpeg","image/webp"].includes(file.type)||file.size>20*1024*1024)
        throw Error("Choose a PNG, JPEG or WebP image under 20 MiB.");
      const img=new Image();
      img.src=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result);
        reader.onerror=()=>reject(Error("Could not open the image."));
        reader.readAsDataURL(file);
      });
      await img.decode();
      if(!box.isConnected||box.id==="largePicture"&&!$("#modal").open)return;
      const w=img.naturalWidth,h=img.naturalHeight;
      const scale=Math.min(1,1600/w,1600/h,Math.sqrt(1024000/(w*h)));
      const canvas=document.createElement("canvas");
      canvas.width=Math.max(1,Math.floor(w*scale));
      canvas.height=Math.max(1,Math.floor(h*scale));
      canvas.getContext("2d",{alpha:false}).drawImage(img,0,0,canvas.width,canvas.height);
      box.innerHTML=`<small>Check for private details. Saving replaces the current image for everyone using this dashboard and pauses automatic capture for this site.</small>
        <div class="row wrap shotTools">${btn("shot-save","Save screenshot","check","primary",s.id)}${btn("shot-cancel","Cancel",null,"quiet",s.id)}</div>`;
      box.prepend(canvas);
    }catch(err){problem(err)}
  };
  input.click();
}

async function saveScreenshot(s,canvas){
  const {width,height}=canvas, dimensions=new DataView(new ArrayBuffer(4));
  dimensions.setUint16(0,width);
  dimensions.setUint16(2,height);
  const pixels=canvas.getContext("2d").getImageData(0,0,width,height).data;
  const body=new Blob([dimensions,pixels],{type:"application/octet-stream"});
  await api("sites/"+s.id+"/screenshot",body);
}

async function shotAction(op,id){
  const s=find(id);
  if(!s)return;
  if(op==="shot-open" || op==="shot-view"){
    showDialog(s.label||nameOf(s),`<div class="shotBox" id="largePicture"></div><div class="row wrap">${badge(s)}${endpoint(s,addressOf(s))}</div>`);
  }
  const box=$("#modal").open?$("#largePicture"):$("#detailPicture");
  if(!box)return;
  if(op==="shot-upload")return chooseScreenshot(s,box);
  if(op==="shot-save")await saveScreenshot(s,box.querySelector("canvas"));
  if(op==="shot-remove"&&!confirm("Remove this image and resume your screenshot settings for this site?"))return;
  if(op==="shot-block"&&box.dataset.captured&&!confirm("Disable screenshots and remove the saved image for this site?"))return;
  const action=op==="shot-refresh"?{force:true}:op==="shot-block"?{blocked:true}:
    (op==="shot-allow"||op==="shot-remove")?{blocked:false}:op==="shot-view"&&canCapture()?{}:undefined;
  await loadPicture(s,box,action,()=>box.isConnected && (box.id!=="largePicture"||$("#modal").open));
  if($("#modal").open&&$("#detailPicture")?.dataset.id===String(s.id))loadPicture(s,$("#detailPicture"),undefined,()=>true).catch(problem);
}
