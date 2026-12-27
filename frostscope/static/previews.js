"use strict";

let previewKey=0,previewLeave;
const canCapture=()=>db.settings.previews && db.settings.screenshot_mode!=="off" && db.browser;
const shotURL=(s,v)=>`/api/sites/${s.id}/screenshot?t=${v}`;
const delayPreview=ms=>new Promise(resolve=>setTimeout(resolve,ms));

const browserGuide="https://github.com/2004lkw/FrostScope-LAN/blob/main/docs/installation.md#website-screenshots";
function previewSettings(c){
  const connected=db.browser?`Screenshot service · v${esc(db.browserVersion)}`:"Screenshot service unavailable";
  const legacy=db.browser&&!db.browserNavigation;
  const needsImage=db.browser&&db.updates?.browser?.issue==="runtime";
  return `${toggle("previews","Website previews","Show previews on hover and on the website details page. Turning this off clears saved previews.")}
    <div class="shotOptions"><div class="row wrap"><span class="pill ${db.browser?"online":""}">${connected}</span>
    ${!db.browser||legacy||needsImage?`<a href="${browserGuide}" target="_blank" rel="noopener noreferrer">${legacy?"Update service to follow redirects":needsImage?"Enable service updates":"Set up automatic screenshots"} ↗</a>`:""}</div>
    <div class="pair"><label>Screenshots<select name="screenshot_mode">
      ${opt("hover","Automatic on first view",c.screenshot_mode)}${opt("manual","Approve per site",c.screenshot_mode)}${opt("off","Excerpts only",c.screenshot_mode)}
    </select></label>
    <label>Refresh every (hours)<input type="number" min="0" max="720" name="screenshot_hours" value="${c.screenshot_hours}" required></label></div>
    ${toggle("screenshot_auto_trust","Auto-trust certificates","Skip HTTPS certificate verification for all screenshots. Enable only on a trusted network.")}
    <small>Set 0 to refresh only on request. Excerpts only clears all images.</small></div>`;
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
  if(!p.browser)return "Screenshot service unavailable.";
  if(s.state!=="online")return "Offline · No saved screenshot";
  if(!p.eligible)return `HTTP ${s.landing_code||s.code||"unknown"} · No screenshot available`;
  return "Ready to capture";
}

function picture(s,p,compact=false){
  const image=p.captured?`<button class="shotImage" type="button" data-do="shot-open" data-id="${s.id}" aria-label="Enlarge screenshot">
    <img src="${shotURL(s,p.captured)}" alt="${esc(nameOf(s))}"><span>${icon("open",14)} Enlarge</span></button>`:
    p.busy||p.blocked?"":textPreview(p.excerpt);
  const status=pictureStatus(s,p);
  const tools=compact||!p.allowed||p.busy?"":`<div class="row wrap shotTools">
    ${p.eligible?btn("shot-refresh",p.captured?"Refresh screenshot":"Capture screenshot","sync","",s.id):""}
    ${btn(p.blocked?"shot-allow":"shot-block",p.blocked?"Allow screenshots":"Disable for this site",null,"quiet",s.id)}</div>`;
  const source=p.error||s.state!=="online"?"Last successful capture":"Captured";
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
async function shotAction(op,id){
  const s=find(id);
  if(!s)return;
  if(op==="shot-open" || op==="shot-view"){
    showDialog(s.label||nameOf(s),`<div class="shotBox" id="largePicture"></div><div class="row wrap">${badge(s)}${endpoint(s,addressOf(s))}</div>`);
  }
  const box=$("#modal").open?$("#largePicture"):$("#detailPicture");
  if(!box)return;
  if(op==="shot-block"&&box.dataset.captured&&!confirm("Disable screenshots and remove the saved image for this site?"))return;
  const action=op==="shot-refresh"?{force:true}:op==="shot-block"?{blocked:true}:
    op==="shot-allow"?{blocked:false}:op==="shot-view"&&canCapture()?{}:undefined;
  await loadPicture(s,box,action,()=>box.isConnected && (box.id!=="largePicture"||$("#modal").open));
  if($("#modal").open&&$("#detailPicture")?.dataset.id===String(s.id))loadPicture(s,$("#detailPicture"),undefined,()=>true).catch(problem);
}
