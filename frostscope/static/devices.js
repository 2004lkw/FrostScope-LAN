"use strict";

let snapshot=null, historyPage=[], historyBefore=[], historyDate="", networkNets=[];
let deviceFilter={subnet:"all",status:"known",term:"",limit:100};
let importedList=null;
const deviceSortKey="frostscope.networkSort";
const deviceCollator=new Intl.Collator(undefined,{numeric:true,sensitivity:"base"});
let devicePreference="ip";
try{devicePreference=localStorage.getItem(deviceSortKey)||"ip"}catch{/* Storage can be disabled. */}

const privacyKey=()=>[db.settings.pihole,db.settings.reverse_dns,db.settings.unifi].join();
const pingOn=()=>snapshot?snapshot.ping:db.settings.ping;
const servicesOn=()=>snapshot?snapshot.services:db.settings.services;
const reverseLabel=h=>h.hostname?`<small class="dnsName" title="Last resolved ${esc(date(h.named_at))}">${esc(h.hostname)}${h.name_state==="resolved"?"":" · cached"}</small>`:"";
const siteAt=w=>{
  if(snapshot)return w;
  const item=find(w.id);
  return !w.triKey||item?.triKey===w.triKey?item:null;
};
const webAt=(s,text)=>snapshot?`<a class="external" href="${esc(s.landing||s.url)}" target="_blank" rel="noopener noreferrer">${esc(text)}${icon("open",14)}</a>`:endpoint(s,text);
const knownHost=h=>h.device_name || h.imported_name!==undefined || h.unifi || isPinned(h.ip) || h.status==="Responding" || h.last_seen || h.hostname || h.dns_aliases?.length || h.labels?.length;
const hasDns=h=>!!(h.hostname || h.dns_aliases?.length || h.unifi?.dns.length);
const dnsOnly=h=>h.status!=="Responding" && hasDns(h);
const runPings=r=>!r.pings?"—":r.pings===r.ping_errors?"Unavailable":
  `${num(r.replies)} / ${num(r.pings-r.ping_errors)}${r.ping_errors?`<small>${num(r.ping_errors)} unavailable</small>`:""}`;

function pingWarning(selected){
  if(!pingOn())return "";
  if(!snapshot && db.pingInfo && !db.pingInfo.ready)
    return `<p class="networkAlert">${esc(db.pingInfo.message)}</p>`;
  const failed=selected.filter(h=>h.ping==="unavailable").length;
  if(!failed)return "";
  return `<p class="networkAlert">Ping was unavailable for ${num(failed)} ${failed===1?"address":"addresses"} at last check.${snapshot?"":" The ICMP socket is available now."}</p>`;
}

// A reference list can contain tens of thousands of rows. Cache the static
// entries separately from results that change on each poll during a scan.
async function liveHosts(){
  if(!db.importedDevices){importedList=null;return api("network")}
  const cfg=db.settings;
  const revision=JSON.stringify([db.nameRevision,cfg.ranges,cfg.map_networks,cfg.exclude]);
  if(importedList?.revision!==revision){
    const names=await api("network/imports");
    if(!db)return [];
    const rows=Object.entries(names).map(([ip,imported_name])=>({
      ip,imported_name,inventory_only:true,status:"Unknown",ping:"untested",web:[],services:[],order:sortIp(ip)
    })).sort((a,b)=>a.order-b.order);
    importedList={revision,rows};
  }
  const stable=importedList.rows;
  const active=await api("network?compact=1");
  const items=[];
  let i=0;
  for(const h of active){
    const n=sortIp(h.ip);
    while(i<stable.length&&stable[i].order<n)items.push(stable[i++]);
    if(stable[i]?.ip===h.ip)h.imported_name=stable[i++].imported_name;
    items.push(h);
  }
  return items.concat(stable.slice(i));
}
async function loadNetwork(){
  const current=snapshot;
  const items=current?current.hosts:await liveHosts();
  if(!db||snapshot!==current)return;
  hosts=new Map(items.map(h=>[h.ip,h]));
  networkNets=networkGroups(items,current?current.boundaries:db.boundaries);
  if(!validSubnet(mapSubnet))mapSubnet="all";
  if(!validSubnet(deviceFilter.subnet))deviceFilter.subnet="all";
}

const networkFocused=()=>document.body.classList.contains("networkFocus");
function focusButton(){
  return networkFocused()?btn("devices-focus","Exit focus","shrink","only primary"):btn("devices-focus","Focus view","expand","only");
}
function setNetworkFocus(active){
  if(active===networkFocused())return;
  document.body.classList.toggle("networkFocus",active);
  const button=$('#page [data-do="devices-focus"]');
  if(button)button.outerHTML=focusButton();
}
function networkActions(){
  return `<div class="row wrap networkActions">${focusButton()}${btn("devices-history","30-day history","history")}
    ${btn("export-network","Export","download")}</div>`;
}

function snapshotBar(){
  return snapshot?`<div class="panel snapshotBar">
    <div>${icon("history")} <b>${esc(date(snapshot.ts))}</b> · ${esc(snapshot.mode)} scan #${snapshot.run}
    ${["targeted","services"].includes(snapshot.mode)?"<small>Includes earlier results for addresses and ports outside this scan.</small>":""}</div>
    ${btn("devices-live","Back to live","sync")}</div>`:scanProgress();
}

const dayKey=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
async function showHistory(){
  const params=new URLSearchParams();
  if(historyDate){
    const end=new Date(historyDate+"T00:00:00");
    end.setDate(end.getDate()+1);
    params.set("until",Math.floor(end.getTime()/1000));
  }
  if(historyBefore.length)params.set("before",historyBefore.at(-1));
  const entries=await api("network/history?"+params);
  historyPage=entries.slice(0,100);
  showDialog("30-day network history",`<div class="section wrap">
    <label>Scans through<input id="historyDate" type="date" max="${dayKey(new Date())}"
       min="${dayKey(new Date(Date.now()-30*86400000))}" value="${historyDate}"></label>
    ${btn("devices-live","Live view","sync")}</div>
    <div class="savedScans">${historyPage.map(s=>`<button type="button" data-do="devices-open" data-id="${s.run}">
        <span><b>${esc(date(s.ts))}</b><small class="capitalize">${esc(s.mode)} · #${s.run}</small></span>
        <span>${num(s.responding)} responding</span>${icon("arrow")}</button>`).join("")||
        "<p>No saved views for this period. Snapshots start with the first completed scan after the update.</p>"}</div>
    <div class="row wrap">${historyBefore.length?btn("devices-newer","Newer","back"):""}
    ${entries.length>100?btn("devices-older","Older","arrow"):""}</div>`);
}

const isPinned=ip=>db.deviceFavorites.includes(ip);
function deviceStar(ip){
  return snapshot?"":btn("devices-pin",(isPinned(ip)?"Remove favorite device ":"Favorite device ")+ip,
    "star","only quiet "+(isPinned(ip)?"gold":""),ip);
}
function nameControl(kind,id,value="",address=id){
  const title=esc(`${value?"Edit":"Add"} ${kind} name for ${address}${value?" · "+value:""}`);
  return `<button type="button" class="quiet nameButton${value?" named":""}" data-do="edit-name"
    data-kind="${kind}" data-id="${esc(id)}" data-value="${esc(value)}" title="${title}" aria-label="${title}">
    ${icon(value?"pencil":"plus",14)}<span>${esc(value||"Add name")}</span></button>`;
}
function importLabel(h){
  return h.imported_name?`<small title="Imported name">${esc(h.imported_name)} · imported</small>`:"";
}
function deviceName(h){
  return snapshot?(h.device_name?`<b class="named">${esc(h.device_name)}</b>`:""):
    nameControl("device",h.ip,h.device_name);
}
function editName(button){
  const open=button.closest("#page,#modal").querySelector(".nameEditor");
  if(open){
    if(open.elements.label.value!==open.previousElementSibling.dataset.value){
      open.elements.label.focus();
      return notice("Save or cancel the name you’re editing first.");
    }
    cancelName(open,false);
  }
  button.hidden=true;
  button.insertAdjacentHTML("afterend",`<form class="nameEditor">
    <input type="text" name="label" aria-label="${esc(button.title)}" placeholder="Custom name"
      autocomplete="off" maxlength="90" enterkeyhint="done">
    <div><button type="submit" class="primary only" title="Save name" aria-label="Save name">${icon("check")}</button>
    ${btn("cancel-name","Cancel edit","close","only quiet")}</div></form>`);
  const input=button.nextElementSibling.elements.label;
  input.value=button.dataset.value;
  input.focus();
  input.select();
}
function cancelName(form,focus=true){
  const button=form.previousElementSibling;
  form.remove();
  button.hidden=false;
  if(focus)button.focus({preventScroll:true});
}
async function saveName(form,label){
  const {kind,id,value:previous}=form.previousElementSibling.dataset;
  const details=form.closest("#modal");
  if(label===previous)return cancelName(form);
  const device=kind==="device";
  await api(device?"network/name":"sites/"+id,{label,previous,...(device?{ip:id}:{})});
  if(!form.isConnected)return;
  const restore=rememberPosition();
  await reload();
  restore();
  if(details?.open)networkDetails(id);
  const root=details||$("#page");
  root.querySelector(`.nameButton[data-kind="${kind}"][data-id="${CSS.escape(id)}"]`)?.focus({preventScroll:true});
  notice(label?"Name saved":"Name removed");
}
function deviceCard(ip){
  const h=hosts.get(ip);
  const title=h?.device_name||h?.imported_name||h?.labels?.[0]||h?.hostname||h?.dns_aliases?.[0]||h?.unifi?.dns[0]?.name||h?.unifi?.devices[0]?.name||ip;
  return `<article class="card" data-anchor="device-${ip}"><div class="section">
    <div class="crop">${h?btn("network-host",title,null,"quiet ipLink",ip):esc(ip)}
    <small>${title===ip?"":ip+" · "}${esc(h?.status||"Outside scope")}</small></div>
    ${deviceStar(ip)}</div></article>`;
}
async function deviceAction(op,id){
  if(op==="devices-sort")return changeDeviceSort(id);
  if(op==="devices-reverse")return changeDeviceSort(id,".deviceSortPicker button");
  if(op==="devices-focus"){
    setNetworkFocus(!networkFocused());
    $('#page [data-do="devices-focus"]').focus({preventScroll:true});
    window.scrollTo(0,0);
    return;
  }
  if(op==="devices-pin"||op==="devices-site"){
    const endpoint=op==="devices-site"?find(id):null;
    const ip=endpoint?endpoint.ip:id;
    const inDetails=!!$("#modal .hostDetail");
    if(endpoint)await api("sites/"+id,{favorite:!endpoint.favorite});
    else await api("network/favorite",{ip,favorite:!isPinned(ip)});
    await reload();
    if(inDetails&&$("#modal").open)networkDetails(ip);
    return;
  }
  if(op==="devices-history"){historyDate=dayKey(new Date());historyBefore=[];return showHistory()}
  if(op==="devices-older"){historyBefore.push(historyPage.at(-1).run);return showHistory()}
  if(op==="devices-newer"){historyBefore.pop();return showHistory()}
  if(op==="devices-more"){deviceFilter.limit+=100;return deviceRows()}
  if(op==="devices-open"||op==="devices-live"){
    snapshot=op==="devices-live"?null:await api("network/history/"+id);
    if(snapshot)snapshot.privacy=privacyKey();
    $("#modal").close();
    if(!["devices","network"].includes(page))return go("devices");
    await render(true);
  }
}

function selectedDevices(){
  return [...hosts.values()].filter(h=>deviceFilter.subnet==="all" || within(deviceFilter.subnet,h.ip));
}

function deviceColumns(){
  const identity={ip:"IP address",name:"Custom name",dns:"DNS names"};
  const clients=db.settings.unifi?clientColumns("UniFi device"):{};
  const results={status:"Status",ping:"Ping",web:"Websites",...(servicesOn()?{services:"Services"}:{}),last:"Last seen"};
  return {all:{...identity,...clients,...results},clients,fields:[...Object.values(identity),...Object.values(results)]};
}
function deviceOrder(columns){
  const desc=devicePreference.startsWith("-");
  const key=desc?devicePreference.slice(1):devicePreference;
  return Object.hasOwn(columns,key)?{key,desc}:{key:"ip",desc:false};
}
const firstDescending=key=>key==="last"||key==="signal";
function changeDeviceSort(key,focusTarget=".deviceTable th[aria-sort] button"){
  const {all}=deviceColumns();
  if(!Object.hasOwn(all,key))return;
  const order=deviceOrder(all);
  if($("#page .nameEditor")){
    $("#deviceSort").value=order.key;
    return notice("Save or cancel the name you’re editing first.");
  }
  const desc=order.key===key?!order.desc:firstDescending(key);
  devicePreference=(desc?"-":"")+key;
  try{localStorage.setItem(deviceSortKey,devicePreference)}catch{/* Keep the choice for this session. */}
  deviceRows();
  $(focusTarget)?.focus({preventScroll:true});
}

// One address can span several client rows. Use its first displayed value
// for the chosen column and keep the MAC and wireless readings together.
function deviceValue(h,key){
  switch(key){
    case "name":return h.device_name||h.imported_name||h.labels?.[0];
    case "dns":return h.hostname||h.dns_aliases?.[0]||h.unifi?.dns[0]?.name;
    case "status":return h.status;
    case "ping":return pingOn()&&h.ping==="reply"&&!h.excluded&&!h.inventory_only?h.latency:null;
    case "web":return h.web[0]?.port;
    case "services":return h.services.length?`${h.services[0].name} ${h.services[0].port}`:null;
    case "last":return h.last_seen;
  }
  if(!h.unifi)return null;
  const clients=visibleClients(h);
  if(key==="client"&&!clients.length)return h.unifi.dns[0]?.location;
  for(const d of clients){
    if(key==="client"&&(d.name||d.location))return d.name||d.location;
    if(key==="mac"&&d.mac)return d.mac;
    const wifi=wifiValues(d);
    if(key==="signal"&&wifi?.measured)return wifi.dbm;
    if(key==="band"&&wifi?.band)return wifi.band;
  }
}
function orderedDevices(items,{key,desc}){
  const direction=desc?-1:1;
  // Compute keys once, including on large imported networks. Missing data
  // stays at the end in either direction and equal values settle in IP order.
  const rows=items.map(h=>{
    const ip=h.order??sortIp(h.ip);
    const value=key==="ip"?ip:deviceValue(h,key);
    return {h,ip,value:value===""?null:value};
  });
  rows.sort((a,b)=>{
    if(a.value==null||b.value==null)return (a.value==null)-(b.value==null)||a.ip-b.ip;
    const diff=typeof a.value==="number"?a.value-b.value:deviceCollator.compare(a.value,b.value);
    return direction*diff||a.ip-b.ip;
  });
  return rows.map(r=>r.h);
}
function filteredDevices(order=deviceOrder(deviceColumns().all)){
  const {term,status}=deviceFilter;
  const test={known:knownHost,unifi:h=>!!h.unifi,favorites:h=>isPinned(h.ip),online:h=>h.status==="Responding",dns:dnsOnly,
    historical:h=>h.last_seen && h.status!=="Responding",silent:h=>h.status==="No response",
    unknown:h=>h.status==="Unknown",excluded:h=>h.excluded,all:()=>true};
  const items=selectedDevices().filter(test[status]).filter(h=>!term || [
    h.ip,h.device_name,h.imported_name,h.hostname,insightText(h),...(h.labels||[]),...(h.categories||[]),...(h.dns_aliases||[]),
    ...h.web.flatMap(w=>[w.port,siteAt(w)?.title]),...h.services.flatMap(s=>[s.port,s.name])
  ].join(" ").toLowerCase().includes(term.toLowerCase().trim()));
  return orderedDevices(items,order);
}

function deviceSortButton(key,label,order,compact=false){
  const active=order.key===key;
  const next=(active?!order.desc:firstDescending(key))?"descending":"ascending";
  const title=esc(`Sort by ${label}, ${next}`);
  const glyph=active?(order.desc?"sortDown":"sortUp"):"sortBoth";
  return `<button type="button" data-do="${compact?"devices-reverse":"devices-sort"}" data-id="${key}" class="deviceSortButton"
    aria-label="${title}" title="${title}">${compact?"":`<span>${esc(label)}</span>`}${icon(glyph,compact?18:14)}</button>`;
}
function deviceRows(){
  const {all,clients,fields}=deviceColumns();
  const order=deviceOrder(all),matched=filteredDevices(order);
  const headers=Object.entries(all).map(([key,label])=>{
    const aria=key===order.key?` aria-sort="${order.desc?"descending":"ascending"}"`:"";
    return `<th scope="col"${Object.hasOwn(clients,key)?' class="clientHeading"':""}${aria}>${deviceSortButton(key,label,order)}</th>`;
  }).join("");
  const count=`${num(matched.length)} ${matched.length===1?"address":"addresses"}`;
  const top=`<div class="section wrap deviceHeading">
    <h2>Devices <small id="deviceCount">${count}</small></h2>
    <div class="deviceSortPicker${db.settings.unifi?" withClients":""}">
      <label for="deviceSort">Sort by</label>
      <select id="deviceSort">${Object.entries(all).map(([key,label])=>opt(key,label,order.key)).join("")}</select>
      ${deviceSortButton(order.key,all[order.key],order,true)}
    </div>
    <a href="#network" id="openMap">Network map ${icon("arrow",15)}</a></div>`;
  const left=$("#deviceRows .tablebox")?.scrollLeft;
  const table=!matched.length?empty("No matching addresses","Change your search or select All records."):
    `<div class="tablebox"><table class="deviceTable${db.settings.unifi?" clientTable":""}${servicesOn()?" withServices":""}"><thead><tr>
      ${headers}</tr></thead>
      ${matched.slice(0,deviceFilter.limit).map(h=>{
        const web=h.web.map(siteAt).filter(Boolean);
        const local=(h.dns_aliases||[]).filter(n=>n!==h.hostname);
        const labels=(h.labels||[]).filter(label=>label!==h.device_name);
        return addressRows(h,[
          `<div class="row deviceIp">${deviceStar(h.ip)}${btn("network-host",h.ip,null,"mono quiet ipLink",h.ip)}</div>`,
          `${deviceName(h)||(labels.length||h.imported_name?"":"—")}${importLabel(h)}${labels.length?`<small title="Website names">${esc(labels.join(" · "))}</small>`:""}<small>${esc(h.categories?.join(" · "))}</small>`,
          `${reverseLabel(h)}${local.length?`<small title="Saved Pi-hole records">${esc(local.join(" · "))}</small>`:""}${unifiNames(h)}${!hasDns(h)?"—":""}`
        ],[
          `<span class="pill ${h.status==="Responding"?"online":""}"><i></i>${esc(h.status)}</span>`,
          esc(pingLabel(h)),
          `<div class="deviceSites">${web.map(s=>webAt(s,String(s.port))+(!snapshot&&s.hasNote?noteButton(s):"")).join(" ")||"—"}</div>`,
          ...(servicesOn()?[h.services.map(s=>`<small>${esc(s.name)} · ${s.port}${!snapshot&&s.hasNote?noteButton(s):""}</small>`).join("")||"—"]:[]),
          `<span title="${esc(date(h.last_seen))}">${snapshot?esc(date(h.last_seen)):esc(age(h.last_seen))}</span>`
        ],fields);
      }).join("")}</table></div>
      ${matched.length>deviceFilter.limit?btn("devices-more","Show more addresses","plus"):""}`;
  $("#deviceRows").innerHTML=top+table;
  if(left&&matched.length)$("#deviceRows .tablebox").scrollLeft=left;
}

async function devicesView(){
  await loadNetwork();
  const inScope=selectedDevices();
  const available=inScope.filter(h=>!h.excluded);
  const count=f=>available.filter(f).length;
  const responding=count(h=>h.status==="Responding");
  const counts=[["Responding",responding],["With DNS names",count(hasDns)],
    ["Web hosts",count(h=>h.web.length)],...(servicesOn()?[["Service hosts",count(h=>h.services.length)]]:[])];
  if(deviceFilter.status==="unifi"&&!db.settings.unifi)deviceFilter.status="known";
  const choices={known:"All known devices",favorites:"Favorites",...(db.settings.unifi?{unifi:"UniFi records"}:{}),online:"Responding",dns:"DNS without response",historical:"Previously seen",
    silent:"No response",unknown:"Unknown",excluded:"Excluded",all:"All records"};
  return heading("Full network",`${num(available.length)} records · ${available.length?Math.round(100*responding/available.length):0}% responding`,networkActions())+snapshotBar()+
    `<section class="panel hostMetrics">${counts.map(([label,value])=>`<div><small>${label}</small><b>${num(value)}</b></div>`).join("")}</section>
    ${pingWarning(inScope)}
    <div class="toolbar"><div class="search">${icon("search")}<input id="deviceSearch" type="search" aria-label="Search devices"
        placeholder="${db.settings.unifi?"IP, name, MAC, vendor, band, service or port":"Search IP, name, service or port"}" value="${esc(deviceFilter.term)}"></div>
      <select id="deviceNet" aria-label="Subnet">${subnetOptions(deviceFilter.subnet,networkNets)}</select>
      <select id="deviceStatus" aria-label="Device status">${Object.entries(choices).map(([k,v])=>opt(k,v,deviceFilter.status)).join("")}</select></div>
      <div id="deviceRows"></div>`;
}

document.addEventListener("input",e=>{
  if(e.target.id==="deviceSearch"){deviceFilter.term=e.target.value;deviceFilter.limit=100;deviceRows()}
});
document.addEventListener("change",e=>{
  if(e.target.id==="deviceSort")changeDeviceSort(e.target.value,"#deviceSort");
  if(e.target.id==="deviceNet"){deviceFilter.subnet=e.target.value;deviceFilter.limit=100;render(true).catch(problem)}
  if(e.target.id==="deviceStatus"){deviceFilter.status=e.target.value;deviceFilter.limit=100;deviceRows()}
  if(e.target.id==="historyDate"){historyDate=e.target.value;historyBefore=[];showHistory().catch(problem)}
});
document.addEventListener("click",e=>{
  if(e.target.closest("#openMap"))mapSubnet=deviceFilter.subnet;
  if(e.target.closest("#openDevices"))deviceFilter={subnet:mapSubnet,status:"all",term:"",limit:100};
});
