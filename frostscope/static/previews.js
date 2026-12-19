"use strict";

let previewKey=0,previewLeave;
const canCapture=()=>db.settings.previews && db.settings.screenshot_mode!=="off" && db.browser;
const shotURL=(s,v)=>`/api/sites/${s.id}/screenshot?t=${v}`;
const delayPreview=ms=>new Promise(resolve=>setTimeout(resolve,ms));

function previewSettings(c){
  return `${toggle("previews","Website previews","Show previews on hover and on the website details page. Turning this off clears saved previews.")}
    <div class="shotOptions"><div class="row wrap"><span class="pill ${db.browser?"online":""}">${db.browser?"Browser connected":"Page excerpts"}</span>
    ${db.browser?"":'<a href="https://github.com/2004lkw/FrostScope-LAN#website-screenshots" target="_blank" rel="noopener noreferrer">Install screenshot browser ↗</a>'}</div>
    <div class="pair"><label>Screenshots<select name="screenshot_mode">
      ${opt("hover","Capture on hover",c.screenshot_mode)}${opt("manual","Approve per site",c.screenshot_mode)}${opt("off","Excerpts only",c.screenshot_mode)}
    </select></label>
    <label>Refresh every (hours)<input type="number" min="0" max="720" name="screenshot_hours" value="${c.screenshot_hours}" required></label></div>
    <small>Refresh applies to captured websites. Set 0 for manual refresh. Excerpts only clears saved images.</small></div>`;
}

function picture(s,p,compact=false){
  const image=p.captured?`<button class="shotImage" type="button" data-do="shot-open" data-id="${s.id}" aria-label="Enlarge screenshot">
    <img src="${shotURL(s,p.captured)}" alt="${esc(nameOf(s))}"><span>${icon("open",14)} Enlarge</span></button>`:preview(s,p.excerpt);
  const status=p.busy?(p.captured?"Refreshing screenshot…":"Rendering screenshot…"):
    p.blocked?"Screenshots disabled for this site":p.error||(p.captured?"":p.eligible?"Ready to capture":"");
  const tools=compact||!p.allowed||!db.browser?"":`<div class="row wrap shotTools">
     ${p.eligible&&!p.busy?btn("shot-refresh",p.captured?"Refresh screenshot":"Capture screenshot","sync","",s.id):""}
     ${btn(p.blocked?"shot-allow":"shot-block",p.blocked?"Allow screenshots":"Disable for this site",null,"quiet",s.id)}</div>`;
  return `${image}${p.captured?`<small class="shotDate">Captured ${esc(date(p.captured))}${s.state!=="online"?" · Last saved":""}</small>`:""}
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
  const action=op==="shot-refresh"?{force:true}:op==="shot-block"?{blocked:true}:
    op==="shot-allow"?{blocked:false}:op==="shot-open"||!canCapture()?undefined:{};
  await loadPicture(s,box,action,()=>box.isConnected && (box.id!=="largePicture"||$("#modal").open));
  if($("#modal").open&&$("#detailPicture"))loadPicture(s,$("#detailPicture"),undefined,()=>true).catch(problem);
}
