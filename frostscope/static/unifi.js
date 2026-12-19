"use strict";

let insightsUI;
function resetInsights(){
  insightsUI={info:null,term:"",location:"all",status:"all",limit:100};
}
resetInsights();
function insightText(h){
  const item=h.unifi;
  if(!item||!db.settings.unifi)return "";
  return [...item.devices.flatMap(d=>[d.location,d.site,d.name,d.kind,d.mac,d.model,...(d.live&&d.wifi?[d.wifi.band,d.wifi.dbm?`${d.wifi.dbm} dBm`:"",d.wifi.bars?`${d.wifi.bars}/5`:""]:[])]),
    ...item.dns.flatMap(d=>[d.location,d.site,d.name]),...item.warnings].join(" ");
}
function unifiNames(h){
  return h.unifi?.dns.map(r=>`<small title="${esc(r.location+" · "+r.site)}">${esc(r.name)} · UniFi${r.fresh?"":" (cached)"}</small>`).join("")||"";
}
function wifiSignal(d,detail=false){
  if(!d.live||d.kind!=="Wireless")return "";
  const {dbm,bars,band}=d.wifi||{};
  const measured=Number.isInteger(dbm)&&Number.isInteger(bars)&&bars>=1&&bars<=5;
  const strength=measured?`${bars} of 5 bars · ${dbm} dBm`:"Signal unavailable";
  const title=esc([band||"Band unavailable",strength,date(d.last)].join(" · "));
  const meter=measured?`<span class="wifiLevel level${bars}" role="img" aria-label="${esc(strength)}">
    <span class="wifiBars" aria-hidden="true">${[1,2,3,4,5].map(i=>`<i class="${i<=bars?"lit":""}"></i>`).join("")}</span>
    <b aria-hidden="true">${bars}/5</b></span>`:"";
  if(!measured&&!band)return '<small>Wi-Fi details unavailable</small>';
  return `<div class="wifiSignal" title="${title}">
    ${meter||"<span>Signal unavailable</span>"}
    <span>${esc(band||"Band unavailable")}</span>
    ${detail&&measured?`<span>${dbm} dBm</span>`:""}</div>`;
}
function clientLink(d,model){
  const identity=[d.mac,model&&d.model].filter(Boolean).join(" · ");
  return `<div class="clientLink">${identity?`<small class="mono">${esc(identity)}</small>`:model?"—":""}${wifiSignal(d)}</div>`;
}
function visibleClients(h){
  const devices=h.unifi.devices;
  const active=devices.filter(d=>d.live);
  return active.length?active:devices.slice(0,1);
}
function insightCell(h,showLink=true){
  if(!h.unifi)return "—";
  const shown=visibleClients(h);
  const dns=h.unifi.dns[0];
  const summary=shown.map(d=>`<div class="clientMeta"><b>${esc(d.name||d.location)}</b>
    <small>${esc([d.name?d.location:"",d.site,d.kind].filter(Boolean).join(" · "))}</small>
    <small class="${d.live?"online":""}">${d.live?"Connected":d.last?"Seen "+esc(age(d.last)):"Offline"}</small>
    ${showLink?clientLink(d,false):""}</div>`).join("");
  return (summary||`<b>${esc(dns.location)}</b><small>${esc(dns.site)} · DNS only</small>`)+
    (h.unifi.warnings.length?'<small class="missing">Check mapping</small>':"");
}
function insightDetails(h){
  const u=h.unifi;
  if(!u||!db.settings.unifi)return "";
  return `<h3>UniFi Insights</h3>${u.warnings.map(w=>`<p class="networkAlert">${esc(w)}</p>`).join("")}
    ${u.devices.map(d=>`<div class="event"><div><b>${esc(d.name||d.kind)}</b>
      <small>${esc([d.location,d.site,d.kind].join(" · "))}</small>
      <small>${esc([d.mac,d.model,d.firmware].filter(Boolean).join(" · "))}</small>
      ${wifiSignal(d,true)}
      ${d.connected?`<small>Session started ${esc(d.connected)}</small>`:""}</div>
      <div>${d.live?"Connected":"Last known"}<small>${esc(date(d.last))}</small></div></div>`).join("")}
    ${u.dns.map(d=>`<div class="event"><b>${esc(d.name)}</b><small>${esc(d.location)} · DNS${d.fresh?"":" · cached"}</small></div>`).join("")}`;
}

function controllerCard(c,busy){
  const s=c.status;
  return `<article class="panel consoleCard">
    <div class="section"><h3>${esc(c.name)}</h3><span class="pill ${s.error?"missing":s.success?"online":""}">
      ${s.error?"Unavailable":s.success?num(s.sites)+(s.sites===1?" site":" sites"):"Awaiting refresh"}</span></div>
    <small class="mono">${esc(c.address)}</small>
    <small>Last success · ${esc(date(s.success))}</small>
    ${s.error||s.notice?`<p class="missing">${esc(s.error||s.notice)}</p>`:""}
    ${busy?"":`<div class="row wrap">${btn("unifi-refresh","Refresh","sync","",c.id)}
      ${btn("unifi-edit","Edit",null,"quiet",c.id)}${btn("unifi-remove","Remove",null,"quiet danger",c.id)}</div>`}
    </article>`;
}
async function insightsView(){
  const ui=insightsUI;
  const [info]=await Promise.all([api("unifi"),loadNetwork()]);
  if(ui!==insightsUI)return "";
  ui.info=info;
  const consoles=info.controllers;
  const busy=info.busy;
  const actions=busy?'<span class="pill">Refreshing consoles…</span>':`<div class="row wrap">
    ${consoles.length?btn("unifi-refresh","Refresh all","sync"):""}${btn("unifi-edit","Add console","plus","primary")}</div>`;
  if(!consoles.some(c=>c.id===ui.location))ui.location="all";
  const title=heading("UniFi Insights","Read-only · Local Network API",actions);
  if(!consoles.length)return title+`<section class="panel"><h2>Connect your first console</h2>
    <p>In UniFi Network, open Integrations and create a local API key. Add one console per location. FrostScope reads all sites available to its key.</p>
    <p>Only addresses in your configured ranges appear here. Console data never adds scan targets or changes DNS.</p></section>`;
  return title+`<div class="section wrap"><h2>Consoles <small>${num(consoles.length)}</small></h2>
    <label class="row"><input type="checkbox" id="consoleAuto" ${info.automatic?"checked":""} ${busy?"disabled":""}>Refresh every 15 minutes</label></div>
    <div class="cards consoleCards">${consoles.map(c=>controllerCard(c,busy)).join("")}</div>
    <div class="section"><h2>In-scope addresses</h2>${btn("export-network","Export","download")}</div>
    <div class="toolbar"><div class="search">${icon("search")}<input id="insightSearch" type="search" aria-label="Search UniFi" placeholder="IP, name, MAC, model or band" value="${esc(ui.term)}"></div>
      <select id="insightConsole" aria-label="Location">${opt("all","All consoles",ui.location)}${consoles.map(c=>opt(c.id,c.name,ui.location)).join("")}</select>
      <select id="insightStatus" aria-label="Reported status">${Object.entries({all:"All records",live:"Connected",wifi:"Wi-Fi clients",weak:"Wi-Fi · 1–2 bars",cached:"Previously seen",dns:"DNS only",warning:"Check mapping"}).map(([k,v])=>opt(k,v,ui.status)).join("")}</select></div>
    <div id="insightRows">${insightRows()}</div>
    ${info.changes.length?`<section class="panel"><h2>Recent changes</h2>${info.changes.map(e=>`<div class="event">
      <div><b>${esc(e.message)}</b><small>${esc(consoles.find(c=>c.id===e.controller)?.name)} · ${esc(e.ip)}</small></div>
      <small>${esc(date(e.ts))}</small></div>`).join("")}</section>`:""}`;
}
function insightSelection(){
  const ui=insightsUI;
  const match=r=>ui.location==="all"||r.id===ui.location;
  const items=[];
  for(const h of hosts.values()){
    if(!h.unifi)continue;
    const devices=h.unifi.devices.filter(match),dns=h.unifi.dns.filter(match);
    if(!devices.length&&!dns.length)continue;
    const live=devices.some(d=>d.live);
    const row={...h,unifi:{...h.unifi,devices,dns,live}};
    if(![row.ip,insightText(row)].join(" ").toLowerCase().includes(ui.term.toLowerCase().trim()))continue;
    if(ui.status==="wifi"&&!devices.some(d=>d.live&&d.kind==="Wireless"))continue;
    if(ui.status==="weak"&&!devices.some(d=>d.live&&d.wifi?.bars<=2))continue;
    if(ui.status==="live"&&!live||ui.status==="cached"&&(live||!devices.length)||
       ui.status==="dns"&&devices.length||ui.status==="warning"&&!row.unifi.warnings.length)continue;
    items.push(row);
  }
  return items;
}
function insightRows(){
  const ui=insightsUI,items=insightSelection();
  if(!items.length)return empty("No matching addresses","Refresh a console or change the filters.");
  return `<div class="tablebox"><table><thead><tr><th>Address · ${num(items.length)}</th><th>Device & location</th>
    <th>MAC / Model · Wi-Fi</th><th>UniFi DNS</th><th>FrostScope</th></tr></thead><tbody>
    ${items.slice(0,ui.limit).map(h=>`<tr><td><div class="row deviceIp">${deviceStar(h.ip)}${btn("network-host",h.ip,null,"mono quiet ipLink",h.ip)}</div></td>
      <td>${insightCell(h,false)}</td><td>${visibleClients(h).map(d=>clientLink(d,true)).join("")||"—"}</td>
      <td>${unifiNames(h)||"—"}</td><td>${esc(h.status)}</td></tr>`).join("")}</tbody></table></div>
    ${items.length>ui.limit?btn("unifi-more","Show more","plus"):""}`;
}
function consoleDialog(c){
  showDialog(c?"Edit console":"Add console",`<form id="consoleForm" data-key="${c?.id||""}" autocomplete="off">
    <label>Location or console name<input name="name" maxlength="80" required value="${esc(c?.name)}" placeholder="Workshop"></label>
    <label>Console IPv4 address or HTTPS URL<input name="address" required value="${esc(c?.address)}" placeholder="https://192.168.50.1"></label>
    <label>Network API key<input name="key" type="password" autocomplete="new-password" maxlength="2048" ${c?'placeholder="Leave blank to keep the stored key"':"required"}></label>
    <small>Use a local key from UniFi Network → Integrations. Use a trusted dashboard connection when entering secrets.</small>
    <label>SHA-256 certificate fingerprint (optional)<input name="fingerprint" autocomplete="off" value="${esc(c?.fingerprint)}"></label>
    <small>For a self-signed console, verify the fingerprint independently before pasting it here. Leave blank for normal HTTPS verification.</small>
    <div class="row wrap">${btn("unifi-certificate","Read fingerprint",null,"quiet")}${btn("unifi-test","Test connection","sync")}</div>
    <div id="consoleResult" role="status"></div><div class="row"><button class="primary">Save console</button>${btn("close","Cancel")}</div>
    </form>`);
}
const sendInsights=(action,fields={})=>api("unifi",{action,revision:insightsUI.info.revision,...fields});
const consoleData=f=>({...Object.fromEntries(new FormData(f)),id:f.dataset.key||undefined});
async function saveConsole(f){
  const saved=await sendInsights("save",consoleData(f));
  if(saved.ok){f.reset();$("#modal").close();await reload();notice("Console saved. Use Refresh to read its sites now.")}
}
async function insightsAction(op,id){
  const info=insightsUI.info,c=info.controllers.find(item=>item.id===id);
  if(op==="unifi-more"){insightsUI.limit+=100;$("#insightRows").innerHTML=insightRows();return}
  if(op==="unifi-edit")return consoleDialog(c);
  if(op==="unifi-remove")return showDialog("Remove console?",`<p>Remove ${esc(c.name)}, its stored key and its cached inventory from FrostScope? This leaves the console unchanged.</p>
    <div class="row">${btn("unifi-confirm","Remove console",null,"danger",id)}${btn("close","Cancel")}</div>`);
  if(op==="unifi-confirm"){$("#modal").close();await sendInsights("remove",{id});return reload()}
  if(op==="unifi-refresh"){await sendInsights("refresh",{id:id||undefined});return reload()}
  const f=$("#consoleForm"),result=$("#consoleResult");
  $("#modalError").textContent="";
  result.textContent="";
  if(op==="unifi-certificate"){
    const response=await sendInsights("fingerprint",{address:f.elements.address.value});
    result.textContent="SHA-256 · "+response.fingerprint;
  }else if(op==="unifi-test"&&f.reportValidity()){
    const r=await sendInsights("test",consoleData(f));
    result.textContent=`Connected · ${r.sites} ${r.sites===1?"site":"sites"}. ${r.notice}`;
  }
}
document.addEventListener("input",e=>{
  if(e.target.id==="insightSearch"){insightsUI.term=e.target.value;insightsUI.limit=100;$("#insightRows").innerHTML=insightRows()}
});
document.addEventListener("change",async e=>{
  const el=e.target;
  if(el.id==="consoleAuto"){
    el.disabled=true;
    try{await sendInsights("automatic",{enabled:el.checked});insightsUI.info.automatic=el.checked}
    catch(err){el.checked=!el.checked;problem(err)}finally{el.disabled=false}
    return;
  }
  if(el.id==="insightConsole")insightsUI.location=el.value;
  else if(el.id==="insightStatus")insightsUI.status=el.value;
  else return;
  insightsUI.limit=100;
  $("#insightRows").innerHTML=insightRows();
});
