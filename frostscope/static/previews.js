"use strict";

let previewKey=0,previewLeave;
const shotURL=(s,v)=>`/api/sites/${s.id}/screenshot?t=${v}`;
const delayPreview=ms=>new Promise(resolve=>setTimeout(resolve,ms));

const browserGuide="https://github.com/2004lkw/FrostScope-LAN/blob/main/docs/installation.md#website-screenshots";
function previewStatus(){
  if(!db.settings.previews||db.settings.screenshot_mode==="off")return "";
  const count=db.savedScreenshots||0;
  const saved=`<small>${num(count)} screenshot${count===1?"":"s"} saved</small>`;
  if(!db.browser)return `${saved}<a href="${browserGuide}" target="_blank" rel="noopener noreferrer">Set up screenshots ↗</a>`;
  return saved;
}
function previewSettings(c){
  return `${toggle("previews","Website previews","Show saved previews on hover and in website details. Turning this off clears saved previews.")}
    <div class="shotOptions"><div class="row wrap" id="previewStatus">${previewStatus()}</div>
    <div class="pair"><label>Screenshots<select name="screenshot_mode">
      ${opt("scan","Automatic during scans",c.screenshot_mode)}${opt("manual","Approve per site",c.screenshot_mode)}${opt("off","Excerpts only",c.screenshot_mode)}
    </select></label>
    <label>Refresh after (hours)<input type="number" min="0" max="720" name="screenshot_hours" value="${c.screenshot_hours}" required></label></div>
    ${toggle("screenshot_auto_trust","Auto-trust certificates","Skip HTTPS certificate verification for all screenshots. Enable only on a trusted network.")}
    <small>Set 0 to refresh saved images only on request. Excerpts only clears all images.</small></div>`;
}

function textPreview(doc){
  if(!doc)return "";
  const content=document.createElement("template");
  content.innerHTML=doc;
  const text=content.content.textContent.replace(/\s+/g," ").trim();
  return text?`<div class="shotText"><b>Text excerpt</b><p>${esc(text.slice(0,440))}${text.length>440?"…":""}</p></div>`:"";
}

function pictureStatus(s,p){
  if(p.blocked)return "Screenshots disabled for this site";
  if(p.captured||db.settings.screenshot_mode==="off")return "";
  if(!p.allowed)return "This address is outside the allowed preview scope.";
  if(s.state!=="online")return "Offline · No saved screenshot";
  if(!p.busy&&/^HTTP \d{3} returned an empty page\./.test(p.error))return `HTTP ${statusOf(s)} · Empty response`;
  if(db.settings.screenshot_mode==="manual")return "No saved screenshot";
  if(p.browser&&!p.eligible)return `HTTP ${s.landing_code||s.code||"unknown"} · No screenshot available`;
  return "Not available until the current or next scan completes.";
}

function picture(s,p,compact=false){
  const image=p.captured?`<button class="shotImage" type="button" data-do="shot-open" data-id="${s.id}" aria-label="Enlarge screenshot">
    <img src="${shotURL(s,p.captured)}" width="1280" height="800" alt="${esc(nameOf(s))}"><span>${icon("open",14)} Enlarge</span></button>`:
    !p.blocked&&(db.settings.screenshot_mode==="off"||!p.browser)?textPreview(p.excerpt):"";
  const status=!compact&&p.error&&!p.busy&&!p.blocked?p.error:pictureStatus(s,p);
  const tools=compact||!p.allowed?"":`<div class="row wrap shotTools">
    ${p.eligible&&!p.busy?btn("shot-refresh",p.captured?"Refresh screenshot":"Capture screenshot","sync","",s.id):""}
    ${btn(p.blocked?"shot-allow":"shot-block",p.blocked?"Allow screenshots":"Disable for this site",null,"quiet",s.id)}</div>`;
  const source=p.error||s.state!=="online"?"Last successful capture":"Captured";
  return `${image}${p.captured?`<small class="shotDate">${source} · ${esc(date(p.captured))}</small>`:""}
    ${status?`<small role="status">${esc(status)}</small>`:""}${tools}`;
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
    if(!p.busy||!action?.force)return;
    await delayPreview(800);
    if(!box.isConnected || !check())return;
    data=undefined;
  }
}

function hidePreview(){
  clearTimeout(tipTimer);clearTimeout(previewLeave);previewKey++;
  const tip=$("#tip");
  tip.hidden=true;
  tip.replaceChildren();
  if(tip.parentElement===$("#modal"))document.body.append(tip);
}
async function showPreview(link){
  const s=find(link.dataset.site),dialog=$("#modal");
  if(!s||!db.settings.previews||!link.isConnected)return;
  if(dialog.open&&!link.closest("#modal .hostDetail"))return;
  const key=++previewKey,tip=$("#tip");
  // Modal dialogs put the rest of the document behind an inert backdrop.
  if(dialog.open)dialog.append(tip);
  tip.innerHTML=`<div class="section"><strong>${esc(nameOf(s))}</strong>${badge(s)}</div>
    ${s.label?`<small class="named">${esc(s.label)}</small>`:""}<div id="hoverPicture" class="shotBox"></div>
    <div class="mono">${esc(addressOf(s))} · HTTP ${statusOf(s)}${s.latency!=null?` · ${s.latency} ms`:""}</div>
    ${reverseLabel(s)}<small>Last seen ${esc(date(s.last))}</small>`;
  const active=()=>key===previewKey&&link.isConnected&&dialog.open===dialog.contains(link);
  await loadPicture(s,$("#hoverPicture"),undefined,active,()=>{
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
  $("#modal").addEventListener("close",hidePreview);
});
document.addEventListener("keydown",e=>{if(e.key==="Escape")hidePreview()});
window.addEventListener("scroll",e=>{if(!$("#tip").contains(e.target))hidePreview()},true);

function loadDetailPicture(){
  const box=$("#detailPicture");
  if(box){
    const site=find(box.dataset.id);
    loadPicture(site,box,undefined,()=>box.isConnected).catch(problem);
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
    op==="shot-allow"?{blocked:false}:undefined;
  await loadPicture(s,box,action,()=>box.isConnected && (box.id!=="largePicture"||$("#modal").open));
  if($("#modal").open&&$("#detailPicture")?.dataset.id===String(s.id))loadPicture(s,$("#detailPicture"),undefined,()=>true).catch(problem);
}
