"use strict";

let mapSubnet = "all", mapLimit = 16;
let hosts = new Map();
const mapLayers = {web:true, services:true, ping:true, dns:true, unifi:true};
// Use unsigned arithmetic throughout, including /0 and the upper half of IPv4.
const pageOf = ip => ip.slice(0,ip.lastIndexOf("."));
const netLabel = net => net.includes("/")?net:net+".0/24";
const ipText = value => [24,16,8,0].map(n=>Math.floor(value/2**n)%256).join(".");
function bounds(net){
  const [ip,prefix]=netLabel(net).split("/");
  const start=sortIp(ip), size=2**(32-Number(prefix));
  return {start,size,prefix:Number(prefix),end:start+size};
}
const includesIp = (range,n) => n>=range.start && n<range.end;
function within(net,ip){
  return net==="all"||!net||includesIp(bounds(net),sortIp(ip));
}

// A mask in Settings is authoritative. For a plain range with no mask, keep
// address pages, splitting any page that would overlap an explicit subnet.
function networkGroups(items,masks=[]){
  const parts=masks.map(bounds), nets=new Set(masks);
  for(const {ip,order} of items){
    const n=order??sortIp(ip);
    if(parts.some(p=>includesIp(p,n)))continue;
    let start=n-n%256, size=256, prefix=24;
    while(parts.some(p=>p.start>=start&&p.start<start+size)){
      size/=2;prefix++;
      start=n-n%size;
    }
    nets.add(prefix===24?pageOf(ip):ipText(start)+"/"+prefix);
  }
  return [...nets].sort((a,b)=>bounds(a).start-bounds(b).start||bounds(a).prefix-bounds(b).prefix);
}
// Nested saved networks stay in the selector. Overview cards cover each IP once.
function mapPages(){
  if(mapSubnet!=="all")return [mapSubnet];
  let end=-1;
  return networkNets.filter(net=>{
    const range=bounds(net);
    if(range.end<=end)return false;
    end=range.end;
    return true;
  });
}
function subnetPath(net,nets=networkNets){
  if(net==="all")return [];
  const sub=bounds(net);
  const root=nets.findLast(item=>{
    const parent=bounds(item);
    return sub.size<parent.size&&sub.start>=parent.start&&sub.end<=parent.end;
  });
  if(!root)return [];
  const trail=[root];
  for(let p=childPrefix(bounds(root).prefix);p<sub.prefix&&p<=24;p+=8){
    const size=2**(32-p);
    trail.push(ipText(sub.start-sub.start%size)+"/"+p);
  }
  return trail;
}
const childPrefix = p => Math.min(32,(Math.floor(p/8)+1)*8);
const validSubnet = net => net==="all"||networkNets.includes(net)||subnetPath(net).length>0;
function subnetOptions(selected,nets=networkNets){
  const extra=selected==="view"||selected==="all"||nets.includes(selected)?[]:
    [...subnetPath(selected,nets).slice(1),selected];
  return opt("all","All networks",selected)+[...new Set([...nets,...extra])].map(net=>opt(net,netLabel(net),selected)).join("");
}
function mapRecord(ip){
  const stored=hosts.get(ip);
  if(stored)return stored;
  if(!snapshot&&db.settings.map_networks?.split("\n").some(net=>net&&within(net,ip))){
    return {ip,inventory_only:true,web:[],services:[],status:"Unknown",ping:"untested"};
  }
}

function pingLabel(h) {
  if (h.excluded) return "Excluded";
  if (h.inventory_only) return "Inventory only";
  if (!pingOn()) return "Ping off";
  return {reply:`Ping ${h.latency} ms`, silent:"No ping reply", unavailable:"Ping unavailable",
          untested:"Not pinged"}[h.ping];
}

function addressLabel(h) {
  if (h.block) return h.label;
  if (h.excluded) return [h.ip,h.device_name,"Excluded"].filter(Boolean).join(" · ");
  return [h.ip,h.device_name,h.imported_name,insightText(h),...(h.labels||[]),h.hostname,...(h.dns_aliases||[]),pingLabel(h),h.web.length ? "Web " + h.web.map(w=>w.port).join(", ") : "",
    ...h.services.map(s=>s.name+" "+s.port)].filter(Boolean).join(" · ");
}

function cellColor(h){
  return responseColor(h)+(mapLayers.unifi&&h.unifi?.live?" unifiMark":"");
}
function responseColor(h) {
  if (h.emptyBlock) return "outside";
  if (h.excluded) return "denied";
  const channels = [];
  if (h.web.length && mapLayers.web) channels.push("web");
  if (h.services.length && mapLayers.services) channels.push("services");
  if (h.ping === "reply" && mapLayers.ping) channels.push("ping");
  if (mapLayers.dns && hasDns(h))
    return (channels.length?"lit "+channels.join("-"):h.status==="No response"?"silent":h.status==="Responding"?"filtered":"untested")+" dnsMark";
  if (channels.length) return "lit " + channels.join("-");
  if (h.status === "Responding") return "filtered";
  if (h.status === "No response") return "silent";
  return h.ping === "unavailable" ? "unavailable" : "untested";
}

function blockCell(ip,items,size) {
  const online=items.filter(h=>h.status==="Responding").length;
  const quiet=items.filter(h=>h.status==="No response").length;
  const excluded=items.length&&items.every(h=>h.excluded);
  const flag=fn=>items.some(fn)?[true]:[];
  const status=online?"Responding":quiet===size?"No response":"Unknown";
  return {ip,block:true,emptyBlock:!items.length,excluded,status,
    label:`${ip} · ${num(online)} responding · ${num(quiet)} no response · ${num(items.length)} of ${num(size)} recorded`,
    ping:items.some(h=>h.ping==="reply")?"reply":"untested",
    web:flag(h=>h.web.length),services:flag(h=>h.services.length),
    hostname:items.some(hasDns),unifi:{live:items.some(h=>h.unifi?.live),dns:[]}};
}

function subnetData(net) {
  const range=bounds(net), aggregate=range.prefix<24, prefix=childPrefix(range.prefix);
  const step=aggregate?2**(32-prefix):1;
  const addresses=Array.from({length:range.size/step},()=>aggregate?[]:undefined);
  let quiet=0,longest=0,last=0,previous=-2,online=0,eligible=0;
  // The API returns numeric address order. Missing and excluded rows break a gap.
  for (const h of hosts.values()) {
    const n=h.order??sortIp(h.ip);
    if(n>=range.end)break;
    if(n<range.start)continue;
    const index=Math.floor((n-range.start)/step);
    if(aggregate)addresses[index].push(h);
    else addresses[index]=h;
    quiet=h.status==="No response"&&!h.excluded?(previous+1===n?quiet+1:1):0;
    if (quiet>longest){longest=quiet;last=n}
    previous=n;
    if (!h.excluded) eligible++;
    if (h.status==="Responding") online++;
  }
  if(aggregate)addresses.forEach((items,i)=>{
    const ip=ipText(range.start+i*step);
    addresses[i]=blockCell(ip+"/"+prefix,items,step);
  });
  const end=n=>aggregate?ipText(n):"."+n%256;
  const span=longest>1?`${end(last-longest+1)}–${end(last)} · ${num(longest)} addresses`:end(last);
  const gap=longest?`Longest stretch with no response <b>${span}</b>`:"No confirmed gaps";
  const count=aggregate?
    `${num(online)} responding · ${num(eligible)} records · ${num(range.size)} addresses · /${prefix} per square`:
    `${num(online)} of ${num(eligible)} responding`;
  return {addresses,count,gap,aggregate,range,step};
}

function subnetCard(net) {
  const {addresses,count,gap,aggregate,range,step}=subnetData(net);
  const first=aggregate?Math.max(0,addresses.findIndex(h=>!h.emptyBlock)):addresses.findIndex(Boolean);
  const columns=Math.min(16,addresses.length);
  const cells=addresses.map((h,i)=>{
    const n=range.start+i*step;
    if (!h) {
      const ip=ipText(n);
      if(!mapRecord(ip))return '<span aria-hidden="true" class="outside"></span>';
      return `<button type="button" class="addressCell outside" data-do="network-host" data-empty="1" data-id="${ip}"
        title="${ip} · No record" aria-label="${ip} · No record" tabindex="${first<0&&i===0?0:-1}"><span>${n%256}</span></button>`;
    }
    const label=esc(addressLabel(h));
    const number=aggregate?ipText(n).split(".")[Math.ceil(childPrefix(range.prefix)/8)-1]:n%256;
    return `<button type="button" class="addressCell ${cellColor(h)}"
      data-do="${aggregate?"network-zoom":"network-host"}" data-id="${h.ip}"
      tabindex="${first===i?0:-1}" aria-label="${label}" title="${label}"><span>${number}</span></button>`;
  });
  const zoom=mapSubnet==="all"?net:subnetPath(net).at(-1)||"all";
  const action=zoom==="all"?"All networks":(mapSubnet==="all"?"Expand ":"Back to ")+netLabel(zoom);
  return `<article class="subnetCard panel" data-anchor="${net}">
    <div class="section"><div><h2>${netLabel(net)}</h2><small>${count}</small></div>
      ${btn("network-zoom",action,mapSubnet==="all"?"open":zoom==="all"?"grid":"back","only",zoom)}</div>
    <div class="addressGrid" data-cols="${columns}" style="--cols:${columns};--rows:${addresses.length/columns}" role="group" aria-label="Addresses in ${netLabel(net)}">${cells.join("")}</div>
    <div class="quietRange">${gap}</div>
    <div class="addressHint">${aggregate?"Select a block to zoom in":"Select a square for details"}</div>
  </article>`;
}

function networkCards() {
  const list = mapPages();
  const all = mapSubnet === "all" && list.length > 1;
  return `<div class="subnetCards ${all?"":"single"}">${list.slice(0,mapLimit).map(subnetCard).join("")}</div>
    ${list.length>mapLimit?btn("network-more","Show more subnets","plus"):""}`;
}

function networkSummary() {
  const selected = Array.from(hosts.values()).filter(h=>within(mapSubnet,h.ip));
  const count = fn=>num(selected.filter(fn).length);
  const totals = {web:count(h=>h.web.length),services:count(h=>h.services.length),ping:count(h=>h.ping==="reply")};
  if(selected.some(h=>h.ping==="unavailable")&&!selected.some(h=>["reply","silent"].includes(h.ping)))totals.ping="Unavailable";
  totals.dns=count(hasDns);
  totals.unifi=count(h=>h.unifi?.live);
  const layers = [["web","Web",true],["services","Services",servicesOn()],["ping","Ping",pingOn()],["dns","DNS",db.settings.reverse_dns||db.settings.pihole||db.settings.unifi],["unifi","UniFi",db.settings.unifi]]
    .filter(([, ,enabled])=>enabled)
    .map(([k,label])=>`<label class="layer ${k}"><input type="checkbox" data-layer="${k}"
      aria-label="${label}" ${mapLayers[k]?"checked":""}><i></i>${label} <b>${totals[k]}</b></label>`).join("");
  const unavailable = selected.some(h=>h.ping==="unavailable");
  const legend = [["silent","No response"],["untested","Untested"],["denied","Excluded"],
    ["filtered","Hidden layer"],["outside","No record"],["unavailable","Ping unavailable"]];
  return `<section class="mapToolbar panel">
    <div class="row wrap"><select id="mapSubnet" aria-label="Subnet">${subnetOptions(mapSubnet)}</select>
      <div class="row wrap mapLayers" role="group" aria-label="Map layers">${layers}</div>
      <div class="mapStats"><b>${count(h=>h.status==="Responding")} responding</b>
        <small>${count(h=>h.status==="No response")} with no response</small>
        <a id="openDevices" href="#devices">Full network ${icon("arrow",14)}</a></div></div>
    <div class="mapLegend">${legend.filter(([k])=>k!=="unavailable"||unavailable)
      .map(([k,label])=>`<span><i class="${k}"></i>${label}</span>`).join("")}</div>
    ${pingWarning(selected)}
    </section>`;
}

function networkView() {
  return heading("Network map","Select a block to zoom in, or an address for details. Split colors show multiple responses.",
    networkActions()) + `<div id="mapStatus">${snapshotBar()}</div>` +
    `<div id="mapContent">${networkSummary()}${networkCards()}</div>`;
}

// Leave the grid, keyboard position and current address hint in place during a scan.
// A changed address range or a switch out of history needs a new grid.
function refreshNetworkMap() {
  const selector = $("#mapSubnet");
  if (!selector || selector.value!==mapSubnet || $(".snapshotBar")) return false;
  const list = mapPages();
  const cards = document.querySelectorAll("#mapContent .subnetCard");
  if (cards.length!==Math.min(mapLimit,list.length) ||
      (list.length>mapLimit)!==!!$('[data-do="network-more"]')) return false;
  for (const [index,card] of cards.entries()) {
    const net = list[index];
    if (card.dataset.anchor!==net) return false;
    const {addresses,count,gap} = subnetData(net);
    const cells = card.querySelector(".addressGrid").children;
    const hint = card.querySelector(".addressHint");
    for (const [i,h] of addresses.entries()) {
      const cell = cells[i];
      if ((cell.dataset.empty?undefined:cell.dataset.id)!==h?.ip) return false;
      if(!h&&!!cell.dataset.empty!==!!mapRecord(ipText(bounds(net).start+i)))return false;
      if (!h) continue;
      const color = "addressCell "+cellColor(h), label = addressLabel(h);
      if (cell.className!==color) cell.className=color;
      if (cell.title!==label) {
        cell.title=label;
        cell.setAttribute("aria-label",label);
        if (hint.dataset.ip===h.ip) hint.textContent=label;
      }
    }
    const total = card.querySelector(".section small"), quiet = card.querySelector(".quietRange");
    if (total.textContent!==count) total.textContent=count;
    if (quiet.innerHTML!==gap) quiet.innerHTML=gap;
  }
  $("#mapStatus").innerHTML=scanProgress();
  const toolbar = $(".mapToolbar"), next = document.createElement("template");
  next.innerHTML=networkSummary();
  if (!toolbar.isEqualNode(next.content.firstElementChild)) toolbar.replaceWith(next.content);
  return true;
}

function chooseSubnet(net) {
  mapSubnet = net;
  mapLimit = 16;
  $("#mapContent").innerHTML = networkSummary() + networkCards();
  $("#mapSubnet").focus({preventScroll:true});
  if(networkFocused())window.scrollTo(0,0);
  else $("#mapContent").scrollIntoView({block:"start"});
}

function networkDetails(ip) {
  const h=mapRecord(ip);
  if (!h) return;
  const web=h.web.map(siteAt).filter(Boolean);
  const names=(h.labels||[]).filter(label=>label!==h.device_name);
  showDialog(ip, `<div class="hostDetail"><div class="row wrap">${deviceStar(ip)}${deviceName(h)}${names.length?`<p>${esc(names.join(" · "))}</p>`:""}</div>
    ${importLabel(h)}
    <div class="row wrap"><span class="pill ${h.status==="Responding"?"online":""}">${h.status}</span>
    ${h.excluded?"":esc(pingLabel(h))}</div>
    ${h.last_seen?`<small>First seen ${esc(date(h.first_seen))} · Last seen ${esc(date(h.last_seen))}</small>`:""}
    ${h.hostname?`<h3>Reverse DNS</h3>${reverseLabel(h)}<small>Last resolved ${esc(date(h.named_at))}</small>`:""}
    ${h.dns_aliases?.length?`<h3>Saved Pi-hole names</h3>${esc(h.dns_aliases.join(" · "))}`:""}
    ${insightDetails(h)}
    ${h.checked?`<small>Checked ${esc(date(h.checked))} · Last reply ${esc(date(h.last))}</small>`:""}
    ${h.excluded?"":`<h3>Websites</h3>${web.map(s=>`<div class="event"><div class="row">${snapshot?"":btn("devices-site",(s.favorite?"Remove favorite website ":"Favorite website ")+s.port,"star","only quiet "+(s.favorite?"gold":""),s.id)}${webAt(s,s.label||nameOf(s))}${snapshot?"":noteButton(s)}</div>${snapshot?`<span>Port ${s.port}</span>`:`<a href="#site/${s.id}" data-do="close" data-site="${s.id}">Port ${s.port} · Details</a>`}</div>`).join("")||"<small>No responding websites</small>"}
    ${servicesOn()?`<h3>Services</h3>${h.services.map(s=>`<div class="event"><div class="row"><b>${esc(s.name)}</b>${snapshot?"":noteButton(s)}</div><span>${s.port}/${s.transport} · ${s.transport==="UDP"?"SNMPv3 reply":"TCP open"}</span></div>`).join("")||"<small>No responding services</small>"}`:""}`}
  </div>`);
}

document.addEventListener("change",e=>{
  if (e.target.id === "mapSubnet") chooseSubnet(e.target.value);
  if (e.target.dataset.layer) {
    mapLayers[e.target.dataset.layer]=e.target.checked;
    for(const card of document.querySelectorAll(".subnetCard")){
      const data=subnetData(card.dataset.anchor);
      const cells=card.querySelector(".addressGrid").children;
      data.addresses.forEach((h,i)=>{if(h)cells[i].className="addressCell "+cellColor(h)});
    }
  }
});
function showAddress(e) {
  const cell=e.target.closest(".addressCell");
  if (cell) {
    const hint = cell.closest(".subnetCard").querySelector(".addressHint");
    hint.dataset.ip=cell.dataset.id;
    hint.textContent=cell.title;
  }
}
document.addEventListener("pointerover",showAddress);
document.addEventListener("focusin",showAddress);
document.addEventListener("keydown",e=>{
  if (!e.target.matches(".addressCell")) return;
  const grid=e.target.parentElement,cols=Number(grid.dataset.cols);
  const steps={ArrowUp:-cols,ArrowDown:cols,ArrowRight:1,ArrowLeft:-1};
  if (!Object.hasOwn(steps,e.key)) return;
  e.preventDefault();
  const cells=[...grid.children],step=steps[e.key];
  for(let i=cells.indexOf(e.target)+step;i>=0&&i<cells.length;i+=step){
    const next=cells[i];
    if(next.dataset.id){e.target.tabIndex=-1;next.tabIndex=0;next.focus();break}
  }
});
