"use strict";

let mapSubnet = "all", mapLimit = 16;
let hosts = new Map();
const mapLayers = {web:true, services:true, ping:true, dns:true, unifi:true};
const subnetOf = ip => ip.slice(0,ip.lastIndexOf("."));
const subnetOptions = (selected,nets=networkNets) => opt("all","All networks",selected) +
  nets.map(net=>opt(net,net+".0/24",selected)).join("");

function pingLabel(h) {
  if (h.excluded) return "Excluded";
  if (!pingOn()) return "Ping off";
  return {reply:`Ping ${h.latency} ms`, silent:"No ping reply", unavailable:"Ping unavailable",
          untested:"Not pinged"}[h.ping];
}

function addressLabel(h) {
  if (h.excluded) return [h.ip,h.device_name,"Excluded"].filter(Boolean).join(" · ");
  return [h.ip,h.device_name,insightText(h),...(h.labels||[]),h.hostname,...(h.dns_aliases||[]),pingLabel(h),h.web.length ? "Web " + h.web.map(w=>w.port).join(", ") : "",
    ...h.services.map(s=>s.name+" "+s.port)].filter(Boolean).join(" · ");
}

function cellColor(h){
  return responseColor(h)+(mapLayers.unifi&&h.unifi?.live?" unifiMark":"");
}
function responseColor(h) {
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

function subnetData(net) {
  const addresses = [];
  let quiet = 0, longest = 0, last = 0, online = 0, eligible = 0;
  for (let i=0;i<256;i++) {
    const h = hosts.get(net+"."+i);
    addresses.push(h);
    quiet = h?.status === "No response" ? quiet+1 : 0;
    if (quiet > longest) {longest=quiet;last=i}
    if (!h) continue;
    if (!h.excluded) eligible++;
    if (h.status === "Responding") online++;
  }
  const span = longest > 1 ? `.${last-longest+1}–.${last} · ${longest} addresses` : `.${last}`;
  const gap = longest ? `Longest stretch with no response <b>${span}</b>` : "No confirmed gaps";
  return {addresses, count:`${online} of ${eligible} responding`, gap};
}

function subnetCard(net) {
  const {addresses,count,gap} = subnetData(net);
  const first = addresses.findIndex(Boolean);
  const cells = addresses.map((h,i)=>{
    if (!h) return '<span aria-hidden="true" class="outside"></span>';
    const label = esc(addressLabel(h));
    return `<button type="button" class="addressCell ${cellColor(h)}"
      style="grid-row:${1+Math.floor(i/16)};grid-column:${1+i%16}" data-do="network-host" data-id="${h.ip}"
      tabindex="${first===i?0:-1}" aria-label="${label}" title="${label}"><span>${i}</span></button>`;
  });
  const zoom = mapSubnet === "all" ? net : "all";
  return `<article class="subnetCard panel" data-anchor="${net}">
    <div class="section"><div><h2>${net}.0/24</h2><small>${count}</small></div>
      ${btn("network-zoom",zoom==="all"?"All networks":"Expand "+net+".0/24",zoom==="all"?"grid":"open","only",zoom)}</div>
    <div class="addressGrid" role="group" aria-label="Addresses in ${net}.0/24">${cells.join("")}</div>
    <div class="quietRange">${gap}</div>
    <div class="addressHint">Select a square for details</div>
  </article>`;
}

function networkCards() {
  const list = mapSubnet === "all" ? networkNets : [mapSubnet];
  const all = mapSubnet === "all" && list.length > 1;
  return `<div class="subnetCards ${all?"":"single"}">${list.slice(0,mapLimit).map(subnetCard).join("")}</div>
    ${list.length>mapLimit?btn("network-more","Show more subnets","plus"):""}`;
}

function networkSummary() {
  const selected = Array.from(hosts.values()).filter(h=>mapSubnet==="all" || subnetOf(h.ip)===mapSubnet);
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
    ["filtered","Hidden layer"],["outside","Outside scope"],["unavailable","Ping unavailable"]];
  return `<section class="mapToolbar panel">
    <div class="row wrap"><select id="mapSubnet" aria-label="Subnet">${subnetOptions(mapSubnet)}</select>
      <div class="row wrap mapLayers" role="group" aria-label="Map layers">${layers}</div>
      <div class="mapStats"><b>${count(h=>h.status==="Responding")} responding</b>
        <small>${count(h=>h.status==="No response")} with no response</small></div></div>
    <div class="mapLegend">${legend.filter(([k])=>k!=="unavailable"||unavailable)
      .map(([k,label])=>`<span><i class="${k}"></i>${label}</span>`).join("")}</div>
    ${pingWarning(selected)}
    </section>`;
}

function networkView() {
  return heading("Network map","Each square is one IP, from .0 to .255. Split colors show multiple responses.",
    networkActions()) + `<div id="mapStatus">${snapshotBar()}</div>` +
    `<div id="mapContent">${networkSummary()}${networkCards()}</div>`;
}

// Leave the grid, keyboard position and current address hint in place during a scan.
// A changed address range or a switch out of history needs a new grid.
function refreshNetworkMap() {
  const selector = $("#mapSubnet");
  if (!selector || selector.value!==mapSubnet || $(".snapshotBar")) return false;
  const list = mapSubnet==="all" ? networkNets : [mapSubnet];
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
      if (cell.dataset.id!==h?.ip) return false;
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
  const h=hosts.get(ip);
  if (!h) return;
  const web=h.web.map(siteAt).filter(Boolean);
  const names=(h.labels||[]).filter(label=>label!==h.device_name);
  showDialog(ip, `<div class="hostDetail"><div class="row wrap">${deviceStar(ip)}${deviceName(h)}${names.length?`<p>${esc(names.join(" · "))}</p>`:""}</div>
    <div class="row wrap"><span class="pill ${h.status==="Responding"?"online":""}">${h.status}</span>
    ${h.excluded?"":esc(pingLabel(h))}</div>
    ${h.last_seen?`<small>First seen ${esc(date(h.first_seen))} · Last seen ${esc(date(h.last_seen))}</small>`:""}
    ${h.hostname?`<h3>Reverse DNS</h3>${reverseLabel(h)}<small>Last resolved ${esc(date(h.named_at))}</small>`:""}
    ${h.dns_aliases?.length?`<h3>Saved Pi-hole names</h3>${esc(h.dns_aliases.join(" · "))}`:""}
    ${insightDetails(h)}
    ${h.checked?`<small>Checked ${esc(date(h.checked))} · Last reply ${esc(date(h.last))}</small>`:""}
    ${h.excluded?"":`<h3>Websites</h3>${web.map(s=>`<div class="event"><div class="row">${snapshot?"":btn("devices-site",(s.favorite?"Remove favorite website ":"Favorite website ")+s.port,"star","only quiet "+(s.favorite?"gold":""),s.id)}${webAt(s,s.label||nameOf(s))}</div>${snapshot?`<span>Port ${s.port}</span>`:`<a href="#site/${s.id}" data-do="close">Port ${s.port} · Details</a>`}</div>`).join("")||"<small>No responding websites</small>"}
    ${servicesOn()?`<h3>Services</h3>${h.services.map(s=>`<div class="event"><b>${esc(s.name)}</b><span>${s.port}/${s.transport} · ${s.transport==="UDP"?"SNMPv3 reply":"TCP open"}</span></div>`).join("")||"<small>No responding services</small>"}`:""}`}
  </div>`);
}

document.addEventListener("change",e=>{
  if (e.target.id === "mapSubnet") chooseSubnet(e.target.value);
  if (e.target.dataset.layer) {
    mapLayers[e.target.dataset.layer]=e.target.checked;
    for (const cell of document.querySelectorAll(".addressCell")) {
      cell.className="addressCell "+cellColor(hosts.get(cell.dataset.id));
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
  const steps={ArrowUp:-16,ArrowDown:16,ArrowRight:1,ArrowLeft:-1};
  if (!Object.hasOwn(steps,e.key)) return;
  e.preventDefault();
  const ip=e.target.dataset.id, net=subnetOf(ip), step=steps[e.key];
  for (let i=Number(ip.split(".")[3])+step;i>=0&&i<256;i+=step) {
    const next=e.target.parentElement.querySelector(`[data-id="${net}.${i}"]`);
    if (next) {e.target.tabIndex=-1;next.tabIndex=0;next.focus();break}
  }
});
