"use strict";
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num=v=>Number(v).toLocaleString();
const date=v=>v?new Date(v*1000).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"}):"Never";
const age=v=>{let d=Math.max(0,Date.now()/1000-v);return !v?"Never":d<60?"Just now":d<3600?Math.floor(d/60)+" min ago":d<86400?Math.floor(d/3600)+" hr ago":Math.floor(d/86400)+" days ago"};
const paths={
 "tri-action":"M5 3h14v12l-6 6H5zM13 21v-6h6M8 7h8M8 11h6",
 pencil:"M4 16 16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1 1-5Zm10-10 4 4",
 copy:"M9 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V10a2 2 0 0 1 2-2ZM16 5V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2",
 unifi:"M3 8q9-8 18 0M6 12q6-6 12 0M9 16q3-3 6 0M11 20h2",
 eye:"M2 12q10-16 20 0Q12 28 2 12ZM8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
 devices:"M3 4h18v12H3zM8 20h8M12 16v4M6 8h2m3 0h7M6 12h2m3 0h7",
 logs:"M4 3h16v18H4zM8 8h8M8 12h8M8 16h4",
 network:"M3 3h6v6H3zM15 3h6v6h-6zM3 15h6v6H3zM15 15h6v6h-6z",
 home:"M3 10 12 3l9 7v11h-6v-8H9v8H3Z",sites:"M3 4h18v16H3ZM3 9h18M6 6.5h.1M9 6.5h.1",
 history:"M4 11a8 8 0 1 1 2 7M4 5v6h6M12 7v5l3 2",
 activity:"M2 12h5l3-8 4 16 3-8h5",scan:"M3 8V3h5M16 3h5v5M3 16v5h5M21 16v5h-5M2 12h20",
 runs:"M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1",
 dns:"M7 3h10v6H7zM4 21h6v-6H4zM14 21h6v-6h-6zM12 9v3M7 15v-3h10v3",
 services:"M5 4h14v6H5zM5 14h14v6H5zM8 7h1M8 17h1",settings:"M3 6h10M17 6h4M3 18h4M11 18h10M15 4a2 2 0 1 0 .01 0M9 16a2 2 0 1 0 .01 0",
 logout:"M10 4H4v16h6M10 12h11m-4-4 4 4-4 4",
 plus:"M12 4v16M4 12h16", arrow:"M5 12h14m-5-5 5 5-5 5",
 download:"M4 16v5h16v-5M12 3v13m-5-5 5 5 5-5",search:"M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5",
 star:"m12 2 3 6.6 7 .9-5 5 1.3 7L12 18l-6.3 3.5 1.3-7-5-5 7-.9Z",
 ban:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M6 6l12 12",
 detail:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v6M12 7h.01",
 open:"M14 3h7v7M21 3 10 14M10 5H4v15h15v-6",
 stop:"M6 6h12v12H6z",close:"M5 5l14 14M5 19 19 5",menu:"M3 6h18M3 12h18M3 18h18",
 panelLeft:"M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 4v16m7-11-3 3 3 3",
 panelRight:"M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 4v16m5-11 3 3-3 3",
 expand:"M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5",
 sortBoth:"m7 9 5-5 5 5M7 15l5 5 5-5",sortUp:"M12 20V4m-6 6 6-6 6 6",sortDown:"M12 4v16m-6-6 6 6 6-6",
 shrink:"M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
 grid:"M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
 check:"M4 12l5 5L20 6",back:"M19 12H5m6-6-6 6 6 6",sync:"M20 11a8 8 0 0 0-14-5L3 9M3 4v5h5M4 13a8 8 0 0 0 14 5l3-3M21 20v-5h-5"
};
const icon=(k,n=18)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const btn=(action,text,glyph,cls="",id="")=>`<button type="button" class="${cls}" data-do="${action}" data-id="${id}" title="${esc(text)}" aria-label="${esc(text)}">${glyph?icon(glyph):""}${cls.includes("only")?"":`<span>${esc(text)}</span>`}</button>`;
const opt=(val,label,sel)=>`<option value="${esc(val)}" ${val===sel?"selected":""}>${esc(label)}</option>`;
const empty=(h,p="")=>`<div class="empty"><div>${icon("scan",26)}</div><h3>${esc(h)}</h3><p>${esc(p)}</p></div>`;
let db,page="",filter="",net="",query="",sort="name",layout="table",visible=[],renderId=0,siteReturn=null,tipTimer,toastTimer,asking=false;
const find=id=>db.sites.find(s=>s.id===+id);
const isRedirect=s=>[301,302,303,307,308].includes(s.code);
const pageTitle=s=>isRedirect(s)&&/^(?:http\s*)?(?:30[12378]\s*)?(?:moved(?: permanently| temporarily)?|found|see other|(?:temporary |permanent )?redirect(?:ing)?)[\s.!…-]*$/i.test(s.title)?"":s.title;
const nameOf=s=>pageTitle(s)||s.landing||(isRedirect(s)?"Redirect · "+s.ip+":"+s.port:s.ip+":"+s.port);
const statusOf=s=>s.landing?s.landing_code||"2xx":s.code;
const addressOf=s=>s.landing||s.ip+":"+s.port;
const stateLabel={online:"Online",offline:"Offline",missing:"Missed",historical:"Imported",excluded:"Excluded",paused:"Unmonitored"};
const stateOf=s=>s.excluded?"excluded":!s.monitored&&s.state!=="historical"?"paused":s.state;
const badge=s=>`<span class="pill ${stateOf(s)}"><i></i>${stateLabel[stateOf(s)]}</span>`;
const endpoint=(s,txt,url=s.landing||s.url)=>`<a class="external" data-site="${s.id}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(txt)}${icon("open",14)}</a>`;
const logo=s=>`<span class="avatar tint${s.id%5}">${esc((pageTitle(s)||"").replace(/[^A-Za-z0-9]/g,"").slice(0,2).toUpperCase())||icon("sites")}</span>`;
const sortIp=ip=>ip.split(".").reduce((n,x)=>256*n+Number(x),0);
function notice(text,bad=false){
  clearTimeout(toastTimer);$("#notice").hidden=false;$("#notice").className=bad?"bad":"";$("#notice").textContent=text;
  toastTimer=setTimeout(()=>$("#notice").hidden=true,bad?8000:3800);
}
function setupLogin(setup){
  $("#login h2").textContent=setup?"Set up FrostScope":"Sign in to FrostScope";
  $("#loginHelp").textContent=setup?"Find the one-time code in Portainer → Containers → FrostScope → Logs. It expires in 15 minutes. Restart the container for a new code.":"Use your dashboard passphrase.";
  for(const id of ["#setupCode","#confirmSetup"]){
    $(id).hidden=!setup;
    $(id+" input").disabled=!setup;
  }
  $("#passwordLabel").textContent=setup?"New passphrase (12 or more characters)":"Passphrase";
  $('#login input[name="password"]').autocomplete=setup?"new-password":"current-password";
  $("#login button").textContent=setup?"Create passphrase":"Sign in";
}
function accessPanel(){
  if(db.passwordSource==="file")return "";
  return `<section class="panel signInPanel"><h2>Dashboard sign-in</h2>
    ${btn("change-password","Change passphrase","settings")}</section>`;
}
function passwordDialog(){
  showDialog("Change passphrase",`<form id="passwordChange">
    <label>Current passphrase<input type="password" name="password" autocomplete="current-password" required></label>
    <label>New passphrase<input type="password" name="newPassword" minlength="12" autocomplete="new-password" required></label>
    <label>Repeat new passphrase<input type="password" name="confirm" minlength="12" autocomplete="new-password" required></label>
    <p>Use at least 12 characters. Other sessions will be signed out.</p>
    <button class="primary">Save passphrase</button></form>`);
}
function resetDialog(){
  showDialog("Clear inventory and history?",`<form id="inventoryReset">
  <p>This permanently deletes all websites (${num(db.sites.length)}), custom names, favorites, notes, previews, service and ping results, scan history, scanner logs and activity.</p>
    <p>Your settings, exclusions, sign-in and saved backups stay intact.</p>
    <p><a href="/api/backup" download>Download a database backup first</a></p>
    <label>Type CLEAR to confirm<input name="confirmation" pattern="CLEAR" autocomplete="off" required></label>
    <div class="row wrap"><button class="danger">Permanently clear inventory</button>${btn("close","Cancel")}</div>
    </form>`);
}
function lock(){
  siteReturn=null;page="";
  setNetworkFocus(false);
  setMenu(false);
  triUI=triDefaults();importedList=null;resetDNS();resetInsights();hosts.clear();snapshot=null;historyPage=[];$("#page").replaceChildren();$("#modal").replaceChildren();
  db=null;$("#app").hidden=true;$("#access").hidden=false;$("#modal").close();hidePreview();$("#login input:enabled").focus();
}
async function api(path,data,file=false){
  const headers={"X-FrostScope":"1"},params={headers};
  if(data!==undefined){
    params.method="POST";
    if(data instanceof FormData)params.body=data;
    else {headers["Content-Type"]="application/json";params.body=JSON.stringify(data)}
  }
  let r=await fetch("/api/"+path,params);
  if(!r.ok){
    if(r.status===401 &&path!=="login")lock();
    const err=await r.json().catch(()=>({}));
    if(db&&path==="updates"&&err.updates)db.updates=err.updates;
    throw new Error(err.error||`Request failed (${r.status})`);
  }
  return file?r.blob():r.json();
}
function showDialog(title,contents){
  if($("#tip")?.parentElement===$("#modal"))hidePreview();
  let d=$("#modal");d.innerHTML=`<div class="section"><h2>${esc(title)}</h2>${btn("close","Close","close","only quiet")}</div>${contents}<p class="error" id="modalError" role="alert"></p>`;
  d.showModal();
}
const mobileMenu=window.matchMedia("(max-width: 1010px)");
// The temporary phone drawer is independent of the saved wide-screen layout.
const compactScreen=window.matchMedia("(max-width: 1190px), (max-width: 1400px) and (any-pointer: coarse)");
const sidebarKey="frostscope.sidebar";
let sidebarChoice=null;
try{sidebarChoice=localStorage.getItem(sidebarKey)}catch{/* Storage can be disabled. */}
function updateSidebarLayout(){
  const hidden=sidebarChoice==="hidden"||(sidebarChoice!=="shown"&&compactScreen.matches);
  document.body.classList.toggle("sidebarHidden",hidden&&!mobileMenu.matches);
  const toggle=$('#bar [data-do="sidebar"]');
  if(!toggle)return;
  const label=hidden?"Show sidebar":"Hide sidebar";
  toggle.title=label;
  toggle.setAttribute("aria-label",label);
  toggle.setAttribute("aria-expanded",String(!hidden));
  toggle.innerHTML=icon(hidden?"panelRight":"panelLeft",22);
}
function toggleSidebar(){
  sidebarChoice=document.body.classList.contains("sidebarHidden")?"shown":"hidden";
  try{localStorage.setItem(sidebarKey,sidebarChoice)}catch{/* Keep the choice for this session. */}
  updateSidebarLayout();
}
compactScreen.addEventListener("change",updateSidebarLayout);
const menuOpen=()=>document.body.classList.contains("menuOpen");
function setMenu(open,restore=false){
  const wasOpen=menuOpen();
  document.body.classList.toggle("menuOpen",open);
  const toggle=$('#bar [data-do="menu"]');
  toggle?.setAttribute("aria-expanded",String(open));
  $("main").inert=open;
  if(open){
    $("#sidebar .sel")?.focus({preventScroll:true});
  }else if(wasOpen){
    if(restore)toggle?.focus({preventScroll:true});
  }
}
mobileMenu.addEventListener("change",()=>{
  updateSidebarLayout();
  if(!mobileMenu.matches)setMenu(false,true);
});
document.addEventListener("keydown",e=>{
  if(e.key!=="Escape")return;
  const editor=e.target?.closest?.(".nameEditor");
  if(editor){e.preventDefault();if(!asking)cancelName(editor);return}
  if($("#modal").open)return;
  if(menuOpen()){e.preventDefault();setMenu(false,true)}
  else if(networkFocused()&&!e.defaultPrevented){
    e.preventDefault();setNetworkFocus(false);
    $('#page [data-do="devices-focus"]')?.focus();
  }
});

function sidebar(){
  // Keep the drawer and its scroll position intact while live results change.
  const rail=$("#sidebar"), layout=[db.version,db.settings.homepage,db.settings.services,db.settings.pihole,db.settings.unifi].join("/");
  if(rail.dataset.layout!==layout){
    const scroll=rail.scrollTop;
    const links=[...(db.settings.homepage?[["home","Home"]]:[]),["devices","Full network"],
      ["network","Network map"],["tri-action",triLabel],["history","All-time seen"],["activity","Activity"],["runs","Scan history"],["logs","Logs"],
      ["scan","Targeted scan"],...(db.settings.pihole?[["dns","Pi-hole Sync"]]:[]),...(db.settings.unifi?[["unifi","UniFi Insights"]]:[])];
    const nav=([k,t])=>`<a href="#${k}">${icon(k)}${esc(t)}${k==="sites"?'<small id="websiteCount"></small>':""}</a>`;
    const item=link=>{
      if(link[0]==="devices")return `${nav(link)}<div class="networkChildren" role="group" aria-label="Full network">
        ${nav(["sites","Websites"])}${db.settings.services?nav(["services","Services"]):""}</div>`;
      return (link[0]==="scan"?"<h4>Tools</h4>":"")+nav(link);
    };
    rail.innerHTML=`<div class="brand"><img src="/assets/mark.svg" alt="">FrostScope${btn("menu-close","Close menu","close","mobile only quiet")}</div><nav>
      <h4>Workspace</h4>${links.map(item).join("")}
      </nav><div class="sidefoot">${nav(["settings","Settings"])}<button data-do="logout">${icon("logout")}Sign out</button>
      <a class="version" href="https://github.com/2004lkw/FrostScope-LAN" target="_blank" rel="noopener noreferrer">FrostScope v${esc(db.version)} ${icon("open",13)}</a></div>`;
    rail.dataset.layout=layout;
    rail.scrollTop=scroll;
  }
  for(const a of rail.querySelectorAll('a[href^="#"]')){
    const active=a.hash==="#"+(page==="site"?siteOrigin():page);
    a.classList.toggle("sel",active);
    if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
  }
  const n=String(db.sites.filter(s=>s.state==="online"&&!s.excluded).length);
  if($("#websiteCount").textContent!==n)$("#websiteCount").textContent=n;
  const next=db.active?"Scan in progress":!db.ready?"Set up your first scan":db.next?nextScan(db.next):"Schedule paused";
  if(!$("#bar .schedule")){
    $("#bar").innerHTML=`${btn("menu","Menu","menu","only quiet mobile")}
      <button type="button" class="sidebarToggle" data-do="sidebar" aria-controls="sidebar"></button>
      <div class="right"><span class="schedule"><i></i><span></span></span><span id="scanControl"></span></div>`;
    const toggle=$('#bar [data-do="menu"]');
    toggle.setAttribute("aria-controls","sidebar");toggle.setAttribute("aria-expanded","false");
    updateSidebarLayout();
  }
  $("#bar .schedule i").classList.toggle("blue",!!db.active);
  if($("#bar .schedule span").textContent!==next)$("#bar .schedule span").textContent=next;
  const control=$("#scanControl");
  if(control.dataset.mode!==(db.active?"stop":"start")){
    control.dataset.mode=db.active?"stop":"start";
    control.innerHTML=db.active?btn("stop","Stop scan","stop","danger"):btn("start","Scan now","scan","primary");
  }
}
function responseCounts(r,details=false){
  const counts=[];
  const count=(n,one,many=one+"s")=>`${num(n)} ${n===1?one:many}`;
  if(r.mode!=="services"){
    counts.push(count(r.hits,"web response"));
    if(details)counts.push(count(r.added,"new website"));
  }
  if(r.service_checks||r.mode==="services"){
    counts.push(count(r.service_hits,"service response"));
    if(details)counts.push(count(r.service_checks,"service check"));
  }
  if(r.pings){
    const replies=count(r.replies,"ping reply","ping replies");
    const completed=r.pings-(r.ping_errors||0);
    if(completed)counts.push(details?`${replies} from ${count(completed,"check")}`:replies);
    if(r.ping_errors)counts.push(`Ping unavailable for ${count(r.ping_errors,"address","addresses")}`);
  }
  return counts.join(" · ");
}
function scanProgress(){
  const r=db.active&&db.runs.find(run=>run.id===db.active);
  if(!r)return "";
  return `<div class="progress"><span>Scanning ${num(r.done)} of ${num(r.total)} ${r.total===1?"check":"checks"}</span>
    <progress aria-label="Scan progress" max="${r.total||1}" value="${r.done}"></progress>
    <span class="responses">${responseCounts(r)}</span></div>`;
}
function directoryView(home){
  const online=db.sites.filter(s=>s.state==="online"&&!s.excluded);
  const down=db.sites.filter(s=>["offline","missing"].includes(stateOf(s)));
  const fresh=db.sites.filter(s=>s.first*1000>Date.now()-86400000);
  const metrics=[[online.length,"Online","online"],[down.length,"Missed or offline","unavailable"],[fresh.length,"New in 24h","new"],[db.sites.length,"All-time seen",""]];
  const header=home?`<section class="hero">
   <div class="eyebrow">${new Date().toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"})}</div>
   <h1>Network overview</h1><p>${num(db.addresses)} addresses &nbsp; · &nbsp; ${db.portCount} ports &nbsp; · &nbsp; ${esc(scheduleLabel(db.settings))}</p>
   <div class="stats">${metrics.map(([n,t,k])=>`<button data-do="metric" data-id="${k}"><strong>${num(n)}</strong>${t}</button>`).join("")}</div>
   </section>`:page==="sites"?listHeading("Websites",btn("export","Export","download")):
    heading("All-time seen","Recorded websites, including excluded and offline addresses.",btn("target","Targeted scan","scan"));
  const progress=page==="sites"?"":scanProgress();
  const favs=home?db.sites.filter(s=>s.favorite):[];
  const pinned=home?db.deviceFavorites.map(deviceCard).join(""):"";
  const favBlock=home?`<section><div class="section"><h2>${icon("star")} Favorites</h2><small>${favs.length?"Drag tiles to reorder":pinned?"":"Star a website or a device in Full network to pin it here"}</small></div>
   ${pinned?`<div class="cards pinnedDevices">${pinned}</div>`:""}
   ${favs.length?`<div class="cards" id="favorites">${favs.map(s=>card(s,true)).join("")}</div>`:""}</section>`:"";
  const networks=networkGroups(db.sites,db.boundaries);
  if(!networks.includes(net))net="";
  return `${header}${progress}${!db.ready?`<section class="setup"><div><h3>Ready to discover your network?</h3><p>Review your ranges and schedule before starting automatic checks. You can also import a previous report.</p></div>${btn("settings","Review settings","settings","primary")}</section>`:""}
   ${favBlock}<section>${page==="sites"?"":`<div class="section"><h2>${home?"Websites":"Results"} <small id="count"></small></h2>${btn("export","Export","download")}</div>`}
   <div class="toolbar"><div class="search">${icon("search")}<input id="query" value="${esc(query)}" placeholder="Search sites, IPs, ports, tags…" aria-label="Search websites"></div>
   <select id="status" aria-label="Filter status">${Object.entries({"":"All statuses",online:"Online",available:"Pages & sign-ins",unavailable:"Missed or offline",offline:"Offline",missing:"Missed",historical:"Imported",excluded:"Excluded",paused:"Unmonitored",unnamed:"Needs a name",named:"Named",star:"Favorites",new:"New in 24h"}).map(([k,v])=>opt(k,v,filter)).join("")}</select>
   <select id="net" aria-label="Filter network">${opt("","All networks",net)+networks.map(n=>opt(n,netLabel(n),net)).join("")}</select>
   <select id="sort" aria-label="Sort sites">${Object.entries({name:"Site name",label:"Custom name",ip:"IP address",last:"Last seen",first:"Newest",port:"Port"}).map(([k,v])=>opt(k,v,sort)).join("")}</select>
   <div class="switcher">${btn("table","List","runs","only "+(layout==="table"?"chosen":""))}${btn("tiles","Tiles","grid","only "+(layout==="tiles"?"chosen":""))}</div></div>
   <div id="results"></div></section>`;
}
function listHeading(title,actions,count=""){
  return `<div class="heading listHeading"><h1>${esc(title)} <small id="count">${esc(count)}</small></h1><div class="row wrap">${actions}</div></div>`;
}
function heading(title,sub,actions=""){
  return `<div class="heading"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div>${actions}</div>`;
}
function controls(s){
  return `<div class="actions">${db.settings.previews?btn("shot-view","Preview website","eye","only quiet",s.id):""}${btn("favorite",s.favorite?"Remove favorite":"Add favorite","star","only quiet "+(s.favorite?"gold":""),s.id)}${noteButton(s)}${btn("detail","View details","detail","only quiet",s.id)}${btn("exclude",s.excluded?"Resume checks":"Do not scan again","ban","only quiet "+(s.excluded?"red":""),s.id)}</div>`;
}
function card(s,fav=false){
  return `<article data-key="${s.id}" data-anchor="${fav?"fav":"site"}-${s.id}" draggable="${fav}" class="card"><div class="row">${logo(s)}<div class="crop">${endpoint(s,nameOf(s))}${s.label?`<small class="named">${esc(s.label)}</small>`:""}<small title="${esc(addressOf(s))}">${esc(addressOf(s))}</small>${reverseLabel(s)}</div></div><div class="section">${badge(s)}${controls(s)}</div></article>`;
}
function matchesStatus(s,filter){
  return !filter||filter===stateOf(s)||(filter==="online"&&s.state==="online"&&!s.excluded)||
      (filter==="available"&&(s.landing||s.code<300||[401,403].includes(s.code))&&s.state==="online"&&!s.excluded)||
      (filter==="unnamed"&&!s.label)||(filter==="named"&&s.label)||(filter==="new"&&s.first*1000>Date.now()-86400000)||(filter==="star"&&s.favorite)||
      (filter==="unavailable"&&["offline","missing"].includes(stateOf(s)));
}
function results(){
  const term=query.toLowerCase().trim();
  visible=db.sites.filter(s=>{
    return matchesStatus(s,filter)&&within(net,s.ip)&&[s.ip,s.hostname,s.port,s.url,s.landing,s.label,s.notes,s.title,s.category,s.code,s.landing_code,s.landing_mime].join(" ").toLowerCase().includes(term);
  });
  visible.sort((a,b)=>sort==="label"?(a.label||"\uffff").localeCompare(b.label||"\uffff",undefined,{numeric:true}):sort==="name"?nameOf(a).localeCompare(nameOf(b),undefined,{numeric:true}):sort==="ip"?sortIp(a.ip)-sortIp(b.ip)||a.port-b.port:sort==="port"?a.port-b.port:b[sort]-a[sort]);
  $("#count").textContent=`${num(visible.length)} ${visible.length===1?"endpoint":"endpoints"}`;
  $("#results").innerHTML=!visible.length?empty(db.sites.length?"No matching websites":"No websites yet",db.sites.length?"Try a different filter or search.":"Run a scan or import a CSV from Settings."):
    layout==="tiles"?`<div class="cards">${visible.map(s=>card(s)).join("")}</div>`:
    `<div class="tablebox"><table><thead><tr><th>Website</th><th>Custom name</th><th>Address</th><th>State</th><th>HTTP</th><th>Last seen</th><th></th></tr></thead><tbody>${visible.map(s=>`<tr data-anchor="site-${s.id}">
    <td><div class="row">${logo(s)}<div class="crop">${endpoint(s,nameOf(s))}<small>${esc(s.category||(isRedirect(s)&&!s.landing?"Destination unverified":s.landing_mime||s.mime)||s.url.split(":")[0].toUpperCase())}</small></div></div></td>
    <td class="customName">${nameControl("website",s.id,s.label,s.ip+":"+s.port)}</td>
    <td class="mono destination" title="${esc(addressOf(s))}">${endpoint(s,addressOf(s))}${reverseLabel(s)}</td><td>${badge(s)}</td><td><code>${statusOf(s)}</code></td>
    <td title="${esc(date(s.last))}">${age(s.last)}</td><td>${controls(s)}</td></tr>`).join("")}</tbody></table></div>`;
}

function timeline(items){
  return items.length?`<div class="panel timeline">${items.map(e=>`<div class="event" data-anchor="event-${e.id}"><div><b>${esc(e.kind)}</b> ${e.site?`<a href="#site/${e.site}">${esc(e.ip?e.ip+":"+e.port:"Details")}</a>`:""}<p>${esc(e.message)}</p></div><small>${date(e.ts)}</small></div>`).join("")}</div>`:empty("No changes yet");
}
function textField(k,label,value,opts=""){
  return `<label>${esc(label)}<input name="${k}" value="${esc(value)}" ${opts}></label>`;
}
function area(k,label,value,lines=3){
  return `<label>${esc(label)}<textarea rows="${lines}" name="${k}">${esc(value)}</textarea></label>`;
}
function toggle(k,label,desc){
  return `<label class="toggle"><span>${label}${desc?`<small>${desc}</small>`:""}</span><input type="checkbox" name="${k}" ${db.settings[k]?"checked":""}></label>`;
}
const originLabels={"tri-action":triLabel,home:"Home",sites:"Websites",devices:"Full network",network:"Network map",
  history:"All-time seen",activity:"Activity",runs:"Scan history",dns:"Pi-hole Sync",unifi:"UniFi Insights",services:"Services"};
function siteOrigin(){
  const source=siteReturn?.page;
  if(!Object.hasOwn(originLabels,source))return "sites";
  if((source==="home"&&!db.settings.homepage)||(source==="dns"&&!db.settings.pihole)||
    (source==="unifi"&&!db.settings.unifi)||(source==="services"&&!db.settings.services))return "sites";
  return source;
}
function detailBack(){
  const source=siteOrigin();
  return `<a class="back" href="#${source}">${icon("back")} ${esc(originLabels[source])}</a>`;
}
async function details(s){
  if(!s)return detailBack()+empty("Unknown website");
  const detail=await api("sites/"+s.id);
  return `${detailBack()}
    <div class="heading"><div><h1>${esc(nameOf(s))}</h1>${s.label?`<p class="named">${esc(s.label)}</p>`:""}${endpoint(s,s.landing||s.url)}</div>${controls(s)}</div>
    <div class="split"><section class="panel"><div class="section">${badge(s)}${btn("recheck","Check now","scan","",s.id)}</div>
      ${db.settings.previews?`<div class="shotBox" id="detailPicture" data-id="${s.id}"></div>`:""}
      ${reverseLabel(s)}<dl>${[["First seen",date(s.first)],["Last seen",date(s.last)],["Last checked",date(s.checked)],
      ["Last HTTP status",statusOf(s)+" · "+(s.landing_mime||s.mime||"No type")],...(s.landing?[["Original address",s.url],["Original response","HTTP "+s.code]]:[]),["Response time",s.latency==null?"Unknown":s.latency+" ms"],
      ["Successful checks",`${s.successes} of ${s.checks}`],["Scheduled",s.monitored&&db.settings.scheduled&&db.ready?"Yes":"No"]].map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      ${s.landing?endpoint(s,"Open original address",s.url):isRedirect(s)?"<p>The destination could not be verified. The link opens the original address. Check allowed ports, exclusions and the redirect on the device.</p>":""}
      <div class="strip">${detail.recent.slice().reverse().map(x=>`<i class="${x.state}" title="${date(x.started)} · ${x.code||"No response"}"></i>`).join("")}</div>
    </section><form class="panel" id="edit" data-key="${s.id}"><h2>Personalize</h2>
      ${textField("label","Custom name",s.label,'maxlength="90"')}${textField("category","Category",s.category,'maxlength="40"')}
      <button class="primary">Save details</button>
      <section class="siteNote"><div class="section"><h3>Admin note</h3>${noteButton(s,false)}</div>
        ${s.notes?`<p>${esc(s.notes)}</p>`:""}</section></form></div>
    <section><h2>Site history</h2>${timeline(detail.events)}</section>`;
}
function updateWarning(b){
  if(!b?.connected||!b.issue)return "";
  if(b.issue==="runtime"){
    const guide=`https://github.com/2004lkw/FrostScope-LAN/blob/v${esc(b.required)}/docs/installation.md#automatic-chromium-captures`;
    return `<p class="alert">Screenshots require Docker image <code>browser-${esc(b.required)}</code> for this release. <a href="${guide}" target="_blank" rel="noopener noreferrer">Installation guide ↗</a></p>`;
  }
  return `<p class="alert">Screenshot update failed verification. Using the version included with the browser image.</p>`;
}
function updatePanel(u){
  const msg = u.restarting?"Restarting FrostScope…":u.message||(u.available?(u.compatible?"A signed update is available.":"This release needs a new Docker image. Import it in Portainer and keep your existing data volume."):u.latest?"FrostScope is up to date.":"Check GitHub for a new stable release.");
  return `<div class="section"><h2>Updates</h2><a href="${esc(u.notes)}" target="_blank" rel="noopener noreferrer">Release notes ${icon("open",14)}</a></div>
  <div class="releaseInfo">${[["Installed","v"+u.current],["Latest",u.latest?"v"+u.latest:"—"],["Docker image","v"+u.base]].map(([t,v])=>`<div><small>${t}</small><strong>${esc(v)}</strong></div>`).join("")}</div>
  <p role="status" class="${u.message?"alert":""}">${esc(msg)}</p>
  ${u.message?'<a href="#logs/application">View application logs</a>':""}
  ${u.automatic&&u.retry_after?`<small>Automatic retry after ${esc(date(u.retry_after))}</small>`:""}
  ${u.failure?`<p class="alert">Version ${esc(u.failure)} failed its startup check. FrostScope recovered automatically. Automatic updates are paused.</p>`:""}
  ${updateWarning(u.browser)}
  <small>Last checked ${esc(date(u.checked))}</small>
  <div class="row wrap">
  ${btn("update-check","Check for updates","sync")}
  ${u.enabled&&u.available&&u.compatible?btn("update-install","Update now","download","primary"):""}
  ${u.enabled&&u.previous?btn("update-rollback","Roll back to v"+u.previous,"history"):""}</div>
  ${u.enabled?`<label class="toggle"><span>Automatic updates<small>Check daily and install signed updates when idle. Sign in again after a restart.</small></span><input type="checkbox" id="autoUpdate" ${u.automatic?"checked":""} ${u.failure?"disabled":""}></label>`:"<small>Install and rollback are available when using the Docker launcher.</small>"}`;
}

async function changeUpdate(action,value){
  if(!db||asking)return;
  const panel=$("#updates");
  asking=true;
  try{
    if(panel){
      for(const el of panel.querySelectorAll("button,input"))el.disabled=true;
      panel.querySelector('[role="status"]').textContent=action==="check"?"Checking GitHub…":"Applying change…";
    }
    const u=await api("updates",{action,value});
    if(!db)return;
    db.updates=u;
    if(u.restarting){
      showDialog("Restarting FrostScope",`<p>Switching to v${esc(value)}. Sign in again when the dashboard returns. If startup fails, FrostScope will restore the last working version.</p>`);
      for(let i=0;i<45;i++){
        await new Promise(done=>setTimeout(done,1400));
        try{
          const state=await api("session");
          if(!state.ok||state.version===value){location.reload();return}
        }catch{}
      }
      throw new Error("Still waiting for the dashboard. Reload the page to check its status.");
    }
    notice(action==="automatic"?"Automatic updates turned "+(u.automatic?"on":"off"):u.available?"New release available":u.browser?.issue?"Dashboard current · Check screenshot service":"You’re up to date");
  }finally{
    if(db&&panel)panel.innerHTML=updatePanel(db.updates);
    asking=false;
  }
}
document.addEventListener("change",e=>{
  if(e.target.id==="autoUpdate")changeUpdate("automatic",e.target.checked).catch(problem);
});
let serviceState="reachable",serviceType="all";
const availabilityNames={reachable:"Responding",seen:"All-time seen",closed:"Closed",unknown:"Unknown",never:"Never seen",all:"All results"};
const serviceQuery=()=>new URLSearchParams({kind:serviceType,availability:serviceState}).toString();
const checkLabel=state=>({open:"TCP open",closed:"TCP closed",responded:"SNMPv3 reply",unknown:"Unknown"})[state]||state;

function serviceRow(s){
  const status=s.responding?"online":s.state==="unknown"?"missing":"";
  const inactive=s.monitored?"":`<small>${s.excluded?"Excluded":"Unmonitored"}</small>`;
  return `<tr data-anchor="${esc(s.ip)}-${esc(s.protocol)}-${s.port}"><td class="mono">${esc(s.ip)}${reverseLabel(s)}</td><td><b>${esc(s.protocol)}</b></td>
    <td class="mono">${s.port}/${s.transport}</td>
    <td><span class="pill ${status}"><i></i>${esc(checkLabel(s.state))}</span>${inactive}</td>
    <td title="First seen ${esc(date(s.first))} · Last seen ${esc(date(s.last))}">${esc(age(s.last))}</td>
    <td title="${esc(date(s.checked))}">${esc(age(s.checked))}</td><td>${noteButton(s)}</td></tr>`;
}

async function servicesView(){
  const serviceNames=serviceChoices();
  if(!Object.hasOwn(serviceNames,serviceType))serviceType="all";
  const {counts,items}=await api("services?"+serviceQuery());
  const select=(id,label,choices,value)=>`<select id="${id}" aria-label="${label}">${
    Object.entries(choices).map(([k,n])=>opt(k,n,value)).join("")
  }</select>`;
  const options=Object.fromEntries(Object.entries(availabilityNames).map(([key,name])=>[key,`${name} (${num(counts[key])})`]));
  const name=serviceNames[serviceType];
  const noMatches=!counts.all?empty(`No ${serviceType==="all"?"service":name} checks yet`,"Run Check services or review the ports and devices in Settings."):
    serviceState==="reachable"?empty("No responding ports","Choose All results to review past checks, including closed and unknown ports."):
    empty("No matching checks","Change the availability filter to see other results.");
  const actions=(db.active?"":btn("service-scan","Check services","sync","primary"))+
    btn("service-settings","Service settings","settings","only")+btn("export-services","Export","download");
  return listHeading("Services",actions,num(items.length)+" "+(items.length===1?"result":"results"))+
    `<section><div class="toolbar">${select("serviceType","Service",serviceNames,serviceType)}
      ${select("serviceState","Availability",options,serviceState)}</div>
    ${items.length?`<div class="tablebox"><table><thead><tr><th>Device</th><th>Service</th><th>Port</th><th>Result</th><th>Last seen</th><th>Checked</th><th>Note</th></tr></thead><tbody>
    ${items.map(serviceRow).join("")}</tbody></table></div>`:noMatches}</section>`;
}

document.addEventListener("change",e=>{
  if(e.target.name==="services")$("#serviceOptions").open=e.target.checked;
  if(e.target.id==="serviceState"||e.target.id==="serviceType"){
    serviceState=$("#serviceState").value;serviceType=$("#serviceType").value;render(true).catch(problem);
  }
});
function settingsView(){
  const c=db.settings;
  return heading("Settings","Configure local discovery, appearance and integrations.")+
  `<form id="settings"><div class="split"><div>
  <section class="panel"><h2>Network scope</h2>
  ${area("map_networks","Inventory networks (optional IPv4 CIDRs)",c.map_networks,2)}
  <small>Group records on the map and include known devices from enabled integrations. Large networks such as a /16 can be viewed here without adding scan targets.</small>
  ${area("ranges","Active checks · private IPs, ranges or CIDRs",c.ranges,2)}
  <small>Up to 4,096 addresses and 135,000 web checks per job.</small>
  ${area("ports","Web ports and port ranges",c.ports,6)}
  ${area("exclude","Exclude IPs, ranges or IP:port pairs",c.exclude)}
  ${toggle("ping","Ping devices","Send one ICMP echo per address included in the scan.")}
  ${db.pingInfo?`<small class="${db.pingInfo.ready?"online":"missing"}">${esc(db.pingInfo.message)}</small>`:""}
  ${toggle("reverse_dns","Reverse DNS","Look up responding IPs through the container’s DNS resolver. Custom names stay separate.")}
  <p>Separate items with commas or line breaks. The saved scope covers ${num(db.addresses)} addresses and ${db.portCount} ports. Only scan networks you manage.</p></section>
  ${schedulePanel(c)}${accessPanel()}</div><div>
  <section class="panel"><h2>Workspace</h2>${toggle("homepage","Personal homepage","Show favorites, an overview and draggable tiles when you sign in.")}${previewSettings(c)}</section>
  <section class="panel"><h2>Plugins</h2>${toggle("pihole","Pi-hole Sync","Adds Pi-hole Sync to Tools. Turning it off keeps your servers and backups.")}${toggle("unifi","UniFi Insights","Read device names, locations and DNS policies from local UniFi consoles. Manage consoles in Tools.")}</section>
  <section class="panel" id="updates">${updatePanel(db.updates)}</section>
  <section class="panel" id="dataPanel"><h2>Data</h2>
  <div class="row wrap">${btn("export-data","Export data","download","primary")}<a class="button" href="/api/backup" download>${icon("download")}Backup database</a></div>
  <small>Choose a report, rows and columns for CSV or HTML.</small>
  <details><summary>Import CSV</summary>
    <label>Device inventory<input id="deviceFile" type="file" accept=".csv"></label>
    <p>Use an IP address column and an optional Device name column. This adds records to saved networks and preserves custom names. Up to 65,536 rows and 5 MB per file.</p>
    <div class="row wrap">${btn("import-devices","Import devices","plus")}
    ${db.importedDevices?btn("clear-devices","Remove imported list ("+num(db.importedDevices)+")",null,"quiet danger"):""}</div>
    <label>Website report<input id="upload" type="file" accept=".csv"></label>
    ${btn("import","Import CSV","plus")}</details>
  <div class="clearInventory"><p>Start fresh while keeping settings, exclusions and saved backups.</p>${btn("reset-inventory","Clear inventory and history","ban","danger")}</div>
  </section></div></div>
  ${serviceOptions(c)}
  <div class="savebar"><span>${db.ready?"Changes apply after saving.":"Saving completes initial setup."}</span><button class="primary">${icon("check")}Save settings</button></div></form>`;
}

function targeted(){
  return heading("Targeted scan","Check a specific part of your configured network once.")+
  `<div class="split"><form id="targeted" class="panel"><h2>Choose a target</h2>
  ${textField("ranges","IP address or range","",'placeholder="192.168.50.1 or 192.168.50.1-192.168.50.20" required')}
  ${textField("ports","Port or port range","",'placeholder="443, 8000-8010" required')}
  <p>One-off ports do not change your schedule. Exclusions always apply.</p>
  <button class="primary" ${db.active?"disabled":""}>${icon("scan")}Run targeted scan</button></form>
  <div class="panel"><h2>Configured networks</h2><pre>${esc(db.settings.ranges)}</pre><h3>Scheduled ports</h3><pre>${esc(db.settings.ports)}</pre>
  <a href="#settings">Edit scope ${icon("arrow")}</a></div></div>`;
}
function runs(){
  return heading("Scan history","Completed, interrupted and scheduled checks.")+scanProgress()+
  (db.runs.length?`<div class="tablebox"><table><thead><tr><th>Scan</th><th>Status</th><th>Checks</th><th>Web responses</th><th>Service responses</th><th>Ping replies</th><th>New sites</th><th>Duration</th><th></th></tr></thead><tbody>
  ${db.runs.map(r=>`<tr data-anchor="run-${r.id}"><td><b class="capitalize">${esc(r.mode)}</b> #${r.id}<small>${date(r.started)}</small></td><td>${esc(r.state)}</td><td>${num(r.done)} / ${num(r.total)}</td><td>${r.mode==="services"?"—":num(r.hits)}</td><td>${r.service_checks?`${num(r.service_hits)} / ${num(r.service_checks)}`:"—"}</td><td>${runPings(r)}</td><td>${r.mode==="services"?"—":num(r.added)}</td><td>${Math.round((r.ended||Date.now()/1000)-r.started)}s</td><td>${btn("run","Results","detail","",r.id)}</td></tr>`).join("")}</tbody></table></div>`:empty("No scans yet","Run a scan or review the schedule in Settings."));
}
let pageVersion;
function checkClientVersion(version){
  // Keep the open tab intact until the user has finished any edits.
  const banner=$("#clientUpdate");
  if(!banner)return;
  pageVersion??=version;
  banner.hidden=!version||pageVersion===version;
  if(!banner.hidden)banner.querySelector("button").textContent=`Refresh to load FrostScope v${version}`;
}
async function refresh(){
  db=await api("state");
  checkClientVersion(db.version);
  if(!db.settings.pihole&&dnsUI.info)resetDNS();
  if(!db.settings.unifi&&insightsUI.info)resetInsights();
  if(snapshot && (snapshot.ts<Date.now()/1000-2592000 || snapshot.privacy!==privacyKey()))snapshot=null;
  $("#access").hidden=true;$("#app").hidden=false;
}
// Wait for the finger to lift and for momentum scrolling to settle. The poller
// keeps fetching state and retries even if the last update ended the scan.
let deferredPage=false, touching=false, movingUntil=0;
function noteMotion(){movingUntil=Date.now()+250}
for(const type of ["touchstart","touchend","touchcancel"]){
  document.addEventListener(type,e=>{touching=e.touches.length>0;noteMotion()},{passive:true});
}
document.addEventListener("scroll",noteMotion,{capture:true,passive:true});
function livePaused(){
  return touching||Date.now()<movingUntil||menuOpen()||$("#modal").open||asking||dragged||$("#page .nameEditor")||
    document.activeElement.closest?.(".toolbar, .mapToolbar :focus-visible, #deviceSort, .deviceSortButton:focus-visible")||!$("#tip").hidden;
}

// Capture immediately before updating the DOM, after any slow API requests.
// Follow the first visible result that survives the update. This includes
// inserts above the viewport and the progress banner appearing or disappearing.
function rememberPosition(){
  const root=$("#page"), y=window.scrollY;
  const tables=()=>Array.from(root.querySelectorAll(".tablebox"));
  const offsets=tables().map(t=>[t.scrollLeft,t.scrollTop]);
  const anchors=[];
  if(y>0){
    for(const item of root.querySelectorAll("[data-anchor]")){
      const rect=item.getBoundingClientRect();
      if(rect.top>=window.innerHeight)break;
      if(rect.bottom<=0)continue;
      // Near the top of a page keep the heading and controls still instead.
      if(!anchors.length&&rect.top>window.innerHeight/3)break;
      anchors.push([item.dataset.anchor,rect.top]);
    }
  }
  return ()=>{
    if(offsets.length)tables().forEach((t,i)=>{
      const offset=offsets[i];
      if(offset&&offset[0]!==t.scrollLeft)t.scrollLeft=offset[0];
      if(offset&&offset[1]!==t.scrollTop)t.scrollTop=offset[1];
    });
    if(y<=0)return;
    let target=y;
    for(const [key,top] of anchors){
      const item=root.querySelector(`[data-anchor="${CSS.escape(key)}"]`);
      if(!item)continue;
      target=item.getBoundingClientRect().top-top+window.scrollY;
      break;
    }
    if(Math.abs(window.scrollY-target)>0.5)window.scrollTo(window.scrollX,target);
  };
}

async function render(keep=false,live=false){
  if(!db)return;
  const token=++renderId;
  deferredPage=false;
  hidePreview();
  let [to,id]=location.hash.slice(1).split("/");
  if(!["home","sites","devices","network","tri-action","history","settings","activity","runs","logs","site","scan","dns","unifi","services"].includes(to)||
    (to==="services"&&!db.settings.services)||(to==="dns"&&!db.settings.pihole)||(to==="unifi"&&!db.settings.unifi)||(to==="home"&&!db.settings.homepage)){
    to=db.settings.homepage?"home":"sites";
  }
  let returning=null;
  if(page!==to){
    live=false;
    if(to==="site"){
      siteReturn=Object.hasOwn(originLabels,page)?{page,restore:rememberPosition(),focused:networkFocused(),ip:find(id)?.ip}:null;
    }else{
      if(page==="site"&&siteReturn?.page===to)returning=siteReturn;
      siteReturn=null;
    }
    page=to;
    setNetworkFocus(!!returning?.focused&&["network","devices"].includes(page));
    if(!keep&&!returning){query=net="";filter=page==="sites"?"online":""}
    window.scrollTo(0,0);
  }
  sidebar();
  if(page==="network"||(page==="home"&&db.deviceFavorites.length))await loadNetwork();
  if(token!==renderId)return;
  const content=page==="tri-action"?await triView():page==="logs"?logsView():page==="settings"?settingsView():page==="activity"?heading("Activity","Latest discoveries and status changes.")+timeline(db.events):
    page==="runs"?runs():page==="site"?await details(find(id)):page==="scan"?targeted():page==="devices"?await devicesView():page==="network"?null:page==="services"?await servicesView():page==="dns"?await dns():page==="unifi"?await insightsView():directoryView(page==="home");
  if(token!==renderId||!db)return;
  if(live&&livePaused()){deferredPage=true;return}
  const restore=live&&rememberPosition();
  if(page==="network"){
    if(!live||!refreshNetworkMap())$("#page").innerHTML=networkView();
  }else $("#page").innerHTML=content;
  if(page==="logs")await openLogs(id);
  if(page==="settings"){
    filterChecks();
    if(id==="services")$("#servicePanel").scrollIntoView({block:"start"});
  }
  if($("#results"))results();
  if($("#deviceRows"))deviceRows();
  if(page==="tri-action")triResults();
  if(triUI.jump)triFocus();
  if(restore)restore();
  if(returning){
    returning.restore();
    if(page==="network"&&returning.ip){
      const cell=$(`.addressCell[data-id="${CSS.escape(returning.ip)}"]`);
      cell?.focus({preventScroll:true});
    }
  }
  if(page==="site")loadDetailPicture();
}
async function reload(){await refresh();await render(true)}
function go(where){
  if(location.hash==="#"+where)return render();
  location.hash=where;
}
async function start(target){
  const r=await api("scan",target?{mode:"targeted",...target}:{mode:"full"});
  notice(`Scan #${r.id} started`);
  await refresh();
  if(target)await go("runs");
  else if(["settings","scan","site"].includes(page))await go("runs");
  else await render(true);
}
async function action(b){
  const op=b.dataset.do,id=b.dataset.id,s=find(id);
  if(op.startsWith("tri-"))return triAction(op,id);
  if(op.startsWith("shot-"))return shotAction(op,id);
  if(op.startsWith("dns-"))return dnsAction(op,id);
  if(op==="edit-name"&&!asking)return editName(b);
  if(op==="cancel-name"&&!asking)return cancelName(b.form);
  if(op==="copy-mac")return copyMac(b);
  if(op.startsWith("unifi-"))return insightsAction(op,id);
  if(op.startsWith("devices-"))return deviceAction(op,id);
  switch(op){
    case "refresh-client":location.reload();break;
    case "logout": await api("logout",{});lock();break;
    case "menu":setMenu(true);break;
    case "sidebar":toggleSidebar();break;
    case "menu-close":setMenu(false,true);break;
    case "close":$("#modal").close();break;
    case "change-password":passwordDialog();break;
    case "reset-inventory":resetDialog();break;
    case "settings":await go("settings");break;
    case "service-settings":await go("settings/services");break;
    case "update-check":await changeUpdate("check");break;
    case "update-install":case "update-rollback":{
      const back=op==="update-rollback",target=back?db.updates.previous:db.updates.latest;
      if(confirm((back?"Roll back to":"Install")+" v"+target+" and restart FrostScope? Sign in again after restart. Unsaved changes will be lost."+(back?" Automatic updates will turn off.":"")))await changeUpdate(back?"rollback":"install",target);
      break;
    }
    case "service-scan":await api("scan",{mode:"services"});await reload();notice("Checking known devices");break;
    case "add-check":addCheckDialog();break;
    case "remove-check":b.closest("tr").remove();filterChecks();break;
    case "export-services":exportDialog("services");break;
    case "export-data":exportDialog();break;
    case "export-network":exportDialog("network");break;
    case "network-host":networkDetails(id);break;
    case "network-zoom":chooseSubnet(id);break;
    case "network-more":mapLimit+=16;$("#mapContent").innerHTML=networkSummary()+networkCards();break;
    case "all-columns":updateColumnCount(true);break;
    case "no-columns":updateColumnCount(false);break;
    case "target":await go("scan");break;
    case "table":case "tiles":layout=op;await render(true);break;
    case "detail":await go("site/"+id);break;
    case "metric":
      query=net="";filter=id;history.pushState(null,"","#history");await render(true);break;
    case "favorite": await api("sites/"+id,{favorite:!s.favorite});await reload();break;
    case "exclude":
      if(!s.excluded&&!confirm(`Stop checking ${s.ip}:${s.port}? Its history will be preserved.`))return;
      await api("sites/"+id,{excluded:!s.excluded});await reload();notice(s.excluded?"Exclusion removed":"Excluded from future checks");break;
    case "start":await start();break;
    case "recheck":await start({ranges:s.ip,ports:String(s.port)});break;
    case "stop":await api("stop",{});notice("Stopping after in-flight checks");break;
    case "export":exportDialog("websites");break;
    case "import-devices":case "clear-devices":{
      const add=op==="import-devices";
      let data={confirmation:"REMOVE LIST"};
      if(add){
        const file=$("#deviceFile").files[0];
        if(!file)throw new Error("Choose a device inventory CSV.");
        data=new FormData();data.append("csv",file);
      }else if(!confirm("Remove the entire imported device list? Custom names, favorites, checks and saved history will stay."))return;
      const r=await api("network/imports",data);
      importedList=null;
      await refresh();
      $("#deviceFile").value="";
      const button=$('[data-do="clear-devices"]');
      if(button)button.remove();
      if(db.importedDevices)b.insertAdjacentHTML("afterend",btn("clear-devices","Remove imported list ("+num(db.importedDevices)+")",null,"quiet danger"));
      notice(num(r.count)+(add?" inventory records added or updated":" imported records removed"));
      break;
    }
    case "import":{
      const f=$("#upload").files[0];if(!f)throw new Error("Choose a CSV report to import.");
      const data=new FormData();data.append("csv",f);
      const r=await api("import",data);await refresh();notice(`${r.added} new historical entries. Save settings to enable the schedule.`);break;
    }
    case "run":{
      const r=db.runs.find(x=>x.id===+id);
      const list=await api("runs/"+id);
      const checks=db.settings.services?await api("runs/"+id+"/services"):[];
      showDialog(`Scan #${r.id}`,`<p>${date(r.started)} · ${r.state}</p><pre>${esc(r.ranges)}\n${esc(r.ports)}</pre>
        <p>${responseCounts(r,true)}</p>${r.snapshot?btn("devices-open","View network at this scan","history","",r.id):""}${checks.map(x=>`<div class="event"><b>${esc(x.ip)}:${x.port} · ${esc(db.serviceCatalog.find(s=>s.kind===x.kind)?.name||x.kind)} check</b>${esc(checkLabel(x.state))}</div>`).join("")}${list.map(v=>`<div class="event"><a href="#site/${v.site}" data-do="close">${esc(addressOf(v))}</a>${v.code||esc(v.state)}</div>`).join("")}`);
      break;
    }
    case "server-add":case "server-edit":case "server-test":case "server-remove":
      await serverAction(op,id);break;
  }
}

function problem(err){
  if($("#modal").open)$("#modalError").textContent=err.message;
  else notice(err.message,true);
}
$("#modal").addEventListener("close",()=>{
  $("#passwordChange")?.reset();
  $("#dnsServerForm")?.remove();
  $("#consoleForm")?.remove();
});
document.addEventListener("click",async e=>{
  if(e.target.id==="shade"||e.target.closest("#sidebar a"))setMenu(false,true);
  const b=e.target.closest("[data-do]");
  if(!b||b.disabled)return;
  hidePreview();b.disabled=true;
  try{await action(b)}catch(err){problem(err)}finally{b.disabled=false}
});
document.addEventListener("input",e=>{
  let el=e.target;
  if(el.id==="query")query=el.value;
  else if(el.id==="net")net=el.value;
  else if(el.id==="status")filter=el.value;
  else if(el.id==="sort")sort=el.value;
  else return;
  results();
});
document.addEventListener("submit",async e=>{
  e.preventDefault();
  const f=e.target,data=Object.fromEntries(new FormData(f));
  if(asking)return;
  asking=true;
  try{
    if(f.id==="login"){
      if(data.code!==undefined&&data.confirm!==data.password)throw new Error("The passphrases do not match.");
      await api("login",{password:data.password,code:data.code});f.reset();setupLogin(false);$("#loginError").textContent="";await reload();
    }else if(f.id==="passwordChange"){
      if(data.newPassword!==data.confirm)throw new Error("The passphrases do not match.");
      await api("passphrase",{password:data.password,newPassword:data.newPassword});
      f.reset();$("#modal").close();notice("Passphrase changed");
    }else if(f.id==="inventoryReset"){
      await api("inventory/reset",{confirmation:data.confirmation});
      f.reset();$("#modal").close();triUI=triDefaults();visible=[];snapshot=null;hosts.clear();filter=net=query="";siteReturn=null;serviceState="reachable";serviceType="all";
      await reload();notice("Inventory and history cleared. Settings and backups kept.");
    }else if(f.id==="triEdit"){
      await triUpdate(f.dataset.key,{...data,action:"save",revision:f.dataset.revision},"Admin note saved");
    }else if(f.id==="consoleForm"){
      await saveConsole(f);
    }else if(f.id==="dnsEntry"){
      await stageEntry(f,data);
    }else if(f.id==="dnsServerForm"){
      await submitServer(f);
    }else if(f.id==="newCheck"){
      await verifyCheck(f);
    }else if(f.id==="settings"){
      const changes=readSettings(f);
      const fresh=!db.ready;
      await api("settings",changes);await reload();
      if(fresh)await go(db.settings.homepage?"home":"sites");
      notice("Settings saved");
    }else if(f.id==="targeted")await start(data);
    else if(f.matches(".nameEditor"))await saveName(f,data.label.trim());
    else if(f.id==="edit"){await api("sites/"+f.dataset.key,data);await reload();notice("Site details saved")}
    else if(f.id==="export")await downloadReport(f,data);
  }catch(err){if(f.id==="login")$("#loginError").textContent=err.message;else problem(err)}
  finally{asking=false}
});
let dragged=null;
document.addEventListener("dragstart",e=>{
  const tile=e.target.closest("#favorites .card");
  if(tile){dragged=tile;e.dataTransfer.setData("text/plain",tile.dataset.key)}
});
document.addEventListener("dragover",e=>{if(dragged)e.preventDefault()});
document.addEventListener("drop",async e=>{
  const dest=e.target.closest("#favorites .card");
  if(!dest||!dragged)return;
  e.preventDefault();
  const ids=[...document.querySelectorAll("#favorites .card")].map(c=>+c.dataset.key);
  const idx=ids.indexOf(+dest.dataset.key);
  ids.splice(ids.indexOf(+dragged.dataset.key),1);ids.splice(idx,0,+dragged.dataset.key);
  dragged=null;
  try{await api("order",{ids});await reload()}catch(err){problem(err)}
});
document.addEventListener("dragend",()=>dragged=null);
window.addEventListener("hashchange",()=>{setMenu(false);render().catch(problem)});
let polling=false,lastPoll=0;
async function drawLiveResults(){
  if(!deferredPage||livePaused())return;
  if(snapshot&&["devices","network"].includes(page)){deferredPage=false;return}
  await render(true,true);
}
setInterval(async()=>{
  if(!db||asking||polling||document.hidden||$("#modal").open||dragged)return;
  polling=true;
  try{
    if(Date.now()-lastPoll<(db.active||db.pluginBusy||db.unifiBusy?2600:15000)){
      await drawLiveResults();
      return;
    }
    lastPoll=Date.now();
    const old=db,past=snapshot;await refresh();
    const insightsChanged=old.settings.unifi!==db.settings.unifi||old.unifiRevision!==db.unifiRevision;
    const namesChanged=old.nameRevision!==db.nameRevision;
    const inventoryChanged=insightsChanged||namesChanged||old.triRevision!==db.triRevision||old.settings.map_networks!==db.settings.map_networks||old.settings.ranges!==db.settings.ranges||old.deviceFavorites.join()!==db.deviceFavorites.join()||old.active||db.active||db.runs[0]?.id!==old.runs[0]?.id||
      old.settings.pihole!==db.settings.pihole||old.settings.reverse_dns!==db.settings.reverse_dns||
      (old.pluginBusy&&!db.pluginBusy)||past!==snapshot;
    const resultsChanged=inventoryChanged&&["home","sites","devices","network","history","activity","runs","services"].includes(page);
    const dnsChanged=page==="dns"&&(!db.settings.pihole||insightsChanged||old.active&&!db.active||old.runs[0]?.id!==db.runs[0]?.id||old.pluginBusy||db.pluginBusy||$("#dnsServers")?.ariaBusy==="true");
    const refreshInsights=page==="unifi"&&(insightsChanged||namesChanged||db.unifiBusy||old.unifiBusy||insightsUI.info?.busy);
    const triChanged=page==="tri-action"&&(old.triRevision!==db.triRevision||old.active&&!db.active||insightsChanged||namesChanged||
      old.settings.services!==db.settings.services||old.settings.pihole!==db.settings.pihole||old.pluginBusy&&!db.pluginBusy||
      db.runs[0]?.id!==old.runs[0]?.id);
    if(resultsChanged||dnsChanged||refreshInsights||triChanged)deferredPage=true;
    await drawLiveResults();
    sidebar();
    if(page==="settings"&&$("#updates")&&!asking&&JSON.stringify(old.updates)!==JSON.stringify(db.updates)){
      $("#updates").innerHTML=updatePanel(db.updates);
    }
    if(page==="settings"&&$("#previewStatus")&&(db.savedScreenshots!==old.savedScreenshots||db.browser!==old.browser)){
      $("#previewStatus").innerHTML=previewStatus();
    }
    if(page==="site"&&db.savedScreenshots!==old.savedScreenshots&&!$("#detailPicture")?.dataset.captured)loadDetailPicture();
    if(page==="logs")await refreshLogs();
  }catch(err){problem(err)}finally{polling=false}
},1000);
(async()=>{
  try{
    const state=await api("session");pageVersion=state.version;setupLogin(state.setup);
    if(state.ok)await reload();
    else lock();
  }catch(err){lock();$("#loginError").textContent=err.message}
})();
