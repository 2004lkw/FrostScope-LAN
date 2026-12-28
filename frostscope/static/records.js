"use strict";

// Local drafts are never sent to Pi-hole until the user confirms a server-by-server review.
function newDnsState(){
  return {tab:"",info:null,ops:[],slots:[],picked:new Set(),term:"",age:"all",filter:"all",limit:100,restore:[],token:null};
}
let dnsUI=newDnsState();
function resetDNS(){dnsUI=newDnsState()}
const dnsKey=o=>JSON.stringify([o.name,o.kind,o.value]);
const dnsOp=(r,action)=>({name:r.name,value:r.value,kind:r.kind,action});
const dnsText=r=>`${r.name} · ${r.kind} · ${r.value}`;
const dnsSlotLabel=(info,s)=>info.nodes.find(n=>n.slot===s)?.node||"";
const dnsTab=(k,title)=>`<button type="button" data-do="dns-tab" data-id="${k}" aria-pressed="${dnsUI.tab===k}">${esc(title)}</button>`;

async function dns(){
  const ui=dnsUI, info=await api("pihole");
  if(ui!==dnsUI)return "";
  const nodes=info.nodes;
  if(info.revision!==ui.info?.revision){
    ui.slots=nodes.filter(n=>!n.readonly).map(n=>n.slot);
    if(ui.ops.length){
      ui.ops=[];notice("Server list changed. The uncommitted draft was cleared.",true);
    }
    ui.picked.clear();
  }
  if(!ui.tab)ui.tab=nodes.length?"records":"servers";
  if(ui.info?.snapshot!==info.snapshot)ui.picked.clear();
  ui.info=info;
  const actions=info.busy?`<span class="pill">Checking servers…</span>`:
    nodes.length?`<div class="row wrap">${btn("dns-refresh","Fetch & compare","download")}
      ${nodes.length>1&&info.time?btn("dns-sync","Sync missing","sync"):""}</div>`:"";
  const tabs=`<div class="logSources dnsTabs">${dnsTab("records",`DNS records · ${num(info.records.length)}`)}
    ${dnsTab("servers",`Servers · ${nodes.length}`)}${dnsTab("history","Backups & history")}</div>`;
  return heading("Pi-hole Sync",info.time?`${nodes.filter(n=>n.online).length} of ${nodes.length} online · Last comparison ${date(info.time)}`:
    "Manage local DNS records across your Pi-hole v6 servers.",actions)+
    `<section id="dnsServers" aria-busy="${info.busy}" data-revision="${esc(info.revision)}">
    <div class="section wrap">${tabs}${info.pending.length?btn("dns-tab",`${info.pending.length} pending`,null,"missing","history"):""}</div>
    ${info.error?`<p class="error">${esc(info.error)}</p>`:""}
    ${ui.tab==="servers"?serverList(info):ui.tab==="history"?dnsHistory(info):recordPanel(info)}
    </section>`;
}

function recordPanel(info){
  if(!info.nodes.length)return serverList(info);
  const ui=dnsUI;
  const actions=info.busy?"":`<div class="row wrap">
      ${btn("dns-add","Add record","plus","primary")}${btn("dns-import","Import CSV","download")}
      <a class="downloadLink" href="/api/pihole/records.csv" download>${icon("download",15)} Export CSV</a></div>`;
  const options=["all","Synced","Missing","Conflict","Offline","Held"];
  return `<div class="section wrap">${actions}<small>Local A, AAAA and CNAME records</small></div>
    ${!info.time?`<p class="networkAlert">Fetch & compare to read the current records before reviewing changes.</p>`:""}
    <div class="panel dnsTargets"><div class="row wrap"><b>Apply to</b>${info.nodes.map(n=>
        `<label title="${esc(n.address)}"><input type="checkbox" data-write="${n.slot}" ${ui.slots.includes(n.slot)?"checked":""} ${n.readonly||info.busy?"disabled":""}>
        ${esc(n.node)}${n.readonly?" · read only":!n.online?" · pending":""}</label>`).join("")}</div>
        <div id="draft">${draftPanel()}</div></div>
    <div class="toolbar"><div class="search">${icon("search")}
      <input id="dnsSearch" type="search" aria-label="Search DNS records" placeholder="Search hostname, IP or alias" value="${esc(ui.term)}"></div>
      <select id="dnsFilter" aria-label="Record status">${options.map(k=>opt(k,k==="all"?"All statuses":k==="Offline"?"Offline server":k,ui.filter)).join("")}</select>
      <select id="dnsAge" aria-label="Last seen">${[["all","Any last seen"],["7","Older than 7 days"],["30","Older than 30 days"],["90","Older than 90 days"],["never","Never seen in scope"],["other","Untracked or uncertain"]].map(([k,label])=>opt(k,label,ui.age)).join("")}</select>
      ${info.busy?"":btn("dns-bulk","Delete selected",null,"danger")}</div>
    <div id="dnsMatrix">${matrix()}</div>`;
}

function draftPanel(){
  const {ops,info}=dnsUI;
  if(!ops.length)return "";
  return `<div class="section wrap"><b>${ops.length} staged</b><div class="row wrap">
    ${btn("dns-discard","Discard",null,"quiet")}${btn("dns-review","Review changes","check","primary")}</div></div>
    <details ${ops.length<6?"open":""}><summary>Staged records</summary>
      ${ops.map((o,i)=>`<div class="event"><span>${opLine(o)}</span>${btn("dns-undo","Remove from draft","close","quiet only",i)}</div>`).join("")}</details>
    ${!info.time?"<small>Fetch & compare before reviewing.</small>":""}`;
}
function opLine(o){
  const match=o.action==="delete"?dnsUI.info.records.find(r=>dnsKey(r)===dnsKey(o)):null;
  const note=match?`<small>${esc([seenLabel(match),...match.seen_by,match.uncertain?"Check mapping":""].filter(Boolean).join(" · "))}</small>`:"";
  return `<b class="${o.action==="add"?"online":"offline"}">${o.action==="add"?"Add":"Delete"}</b> ${esc(dnsText(o))}${note}`;
}

function seenLabel(r){
  return r.last_seen?age(r.last_seen):!r.tracked?"Untracked":r.uncertain?"Uncertain":"Never seen";
}
function inAgeRange(r,key){
  if(key==="all")return true;
  if(!r.tracked||r.uncertain)return key==="other";
  if(key==="never")return !r.last_seen;
  return key!=="other"&&r.last_seen&&r.last_seen<Date.now()/1000-Number(key)*86400;
}
function showEvidence(r){
  const ips=r.addresses.join(", ");
  return showDialog(r.name,`<p>${esc(r.kind+" · "+r.value)}</p>
    ${ips?`<p>Matched IP · ${esc(ips)}</p>`:""}
    <p>Observations follow the IP address. A DNS record alone does not prove the device responded. An address can be reassigned.</p>
    ${r.uncertain?"<p class='networkAlert'>Check this mapping. Records conflict, resolve to multiple addresses or have an unresolved alias.</p>":""}
    ${!r.tracked?"<p>This address is excluded, outside the configured ranges or has no matching IPv4 address.</p>":""}
    ${r.evidence.map(e=>`<div class="event"><div><b>${esc(e.source)}</b><small>${esc(e.ip)}</small></div>${esc(date(e.ts))}</div>`).join("")||"<small>No saved replies for this address.</small>"}`);
}

function matrix(){
  const ui=dnsUI, info=ui.info;
  const rows=info.records.map((r,i)=>[r,i]).filter(([r])=>{
    if(!inAgeRange(r,ui.age))return false;
    if(![dnsText(r),...r.seen_by,...r.addresses].join(" ").toLowerCase().includes(ui.term.trim().toLowerCase()))return false;
    if(ui.filter==="Offline")return info.nodes.some(n=>!n.online);
    if(ui.filter==="Held")return r.held;
    return ui.filter==="all"||ui.filter===r.status;
  });
  if(!rows.length)return empty(info.records.length?"No matching records":"No saved records",
       info.records.length?"Try another search or status.":"Use Fetch & compare or stage your first record.");
  const cell=(n,r)=>{
    const present=r.slots.includes(n.slot), conflict=r.clashes.some(c=>c.slots.includes(n.slot));
    const label=conflict?(present?"Multiple":"Different"):present?"Present":n.last?"Missing":"Unknown";
    const color=!n.online?"":conflict?"offline":present?"online":"missing";
    return `<td><span class="pill ${color}">${label}</span>${!n.online&&n.last?"<small>Last known</small>":""}</td>`;
  };
  const action=i=>info.busy?"":`<div class="row wrap">${noteButton(info.records[i])}${btn("dns-edit","Edit",null,"quiet",i)}
       ${btn("dns-delete","Delete",null,"quiet danger",i)}</div>`;
  return `<div class="section"><small>${num(rows.length)} ${rows.length===1?"record":"records"} · ${num(ui.picked.size)} selected</small></div>
    <div class="tablebox"><table><thead><tr><th><input id="dnsSelect" type="checkbox" aria-label="Select visible records"
      ${rows.slice(0,ui.limit).every(([r])=>ui.picked.has(dnsKey(r)))?"checked":""}></th>
      <th>Hostname</th><th>Type</th><th>Value</th><th>Last seen</th><th>Seen by</th><th>Status</th>${info.nodes.map(n=>
        `<th title="${esc(n.address)}">${esc(n.node)}<small class="${n.online?"online":"missing"}">${n.online?"Online":info.time?"Offline":"Not checked"}</small></th>`).join("")}<th></th></tr></thead>
    <tbody>${rows.slice(0,ui.limit).map(([r,i])=>`<tr data-anchor="${esc(dnsKey(r))}">
      <td><input type="checkbox" data-pick="${i}" aria-label="Select ${esc(dnsText(r))}" ${ui.picked.has(dnsKey(r))?"checked":""}></td>
      <td><b>${esc(r.name)}</b>${r.held?"<small>Held from sync</small>":""}</td>
      <td>${esc(r.kind)}</td><td class="mono">${esc(r.value)}</td>
      <td>${btn("dns-seen",seenLabel(r),null,"quiet ipLink",i)}
        ${r.last_seen?`<small>${esc(date(r.last_seen))}</small>`:""}
        ${r.uncertain?"<small class='missing'>Check mapping</small>":r.last_seen&&!r.tracked?"<small>Untracked</small>":""}</td>
      <td>${esc(r.seen_by.join(", ")||"—")}</td>
      <td>${r.clashes.length?btn("dns-conflict","Conflict",null,"danger",i):`<span class="pill ${r.status==="Synced"?"online":"missing"}">${r.status==="Offline"?"Unverified":r.status}</span>`}</td>
      ${info.nodes.map(n=>cell(n,r)).join("")}<td>${action(i)}</td></tr>`).join("")}</tbody></table></div>
      ${rows.length>ui.limit?btn("dns-more","Show more records","plus"):""}`;
}

function dnsHistory(info){
  const changes=item=>`<details><summary>${esc(item.node)} · ${item.state} · ${date(item.ts)}</summary>
      <p>${esc(item.address)} · ${esc(item.message)}</p>${item.ops.map(op=>`<div>${opLine(op)}</div>`).join("")}
      ${item.before_id?`<small>Before · ${downloads(item.before_id)}</small>`:""}
      ${item.after_id?`<small>After · ${downloads(item.after_id)}</small>`:""}
      ${item.state==="pending"&&!info.busy?btn("dns-retry","Review retry","sync","",item.id):""}</details>`;
  return `${info.pending.length?`<section class="panel"><h2>Pending changes</h2>
    <p>Refresh after a server returns, then review each retry. Pending changes never run automatically.</p>
    ${info.pending.map(changes).join("")}</section>`:""}
    <section class="panel"><h2>Change history</h2>${info.history.filter(h=>h.state!=="pending").map(changes).join("")||"<p>No completed commits yet.</p>"}</section>
    <section class="panel dnsDownloads"><h2>DNS backups</h2>
    ${info.backups.map(b=>`<div class="event wrap"><div><b>${esc(b.node)}</b> · ${esc(b.reason)}
      <small>${date(b.ts)} · ${esc(b.address)}</small></div><div class="row wrap">${downloads(b.id)}
      ${btn("dns-restore","Restore record",null,"quiet",b.id)}</div></div>`).join("")||"<p>Fetch & compare saves a copy of each online server.</p>"}</section>`;
}

function addDraft(ops){
  const ui=dnsUI;
  const staged=new Map(ui.ops.map(o=>[dnsKey(o),o]));
  for(const op of ops){
    const k=dnsKey(op);
    if(staged.has(k)&&staged.get(k).action!==op.action)staged.delete(k);
    else staged.set(k,op);
  }
  if(staged.size>2000)throw new Error("Stage at most 2,000 records at a time.");
  ui.ops=[...staged.values()];ui.picked.clear();ui.tab="records";
  $("#modal").close();
  return render(true);
}

function entryDialog(r,index){
  showDialog(r?"Edit DNS record":"Add DNS record",`<form id="dnsEntry" data-row="${r?index:""}">
    <label>Hostname<input name="name" autofocus required maxlength="254" spellcheck="false" value="${esc(r?.name)}" placeholder="printer.home.arpa"></label>
    <label>Type<select name="kind">${["A","AAAA","CNAME"].map(k=>opt(k,k,r?.kind)).join("")}</select></label>
    <label>Address or CNAME target<input name="value" required maxlength="266" spellcheck="false" value="${esc(r?.value)}"></label>
    <small>Use target.example,60 for an optional CNAME TTL.</small>
    <button class="primary">Stage change</button></form>`);
}
async function stageEntry(form,data){
  const ops=[dnsOp(data,"add")];
  if(form.dataset.row!=="")ops.unshift(dnsOp(dnsUI.info.records[Number(form.dataset.row)],"delete"));
  return addDraft(ops);
}

async function reviewDNS(mode,id){
  const ui=dnsUI,info=ui.info;
  if(ui.ops.length && mode!=="manual")throw new Error("Commit or discard the staged changes first.");
  const result=await api("pihole",{action:"review",mode,id,slots:ui.slots,ops:ui.ops,revision:info.revision,snapshot:info.snapshot});
  if(ui!==dnsUI||page!=="dns")return;
  ui.token=result.token;
  showDialog("Review DNS changes",`<p>Each online server is backed up before writing. Offline changes wait for a reviewed retry.</p>
    ${result.plans.map(p=>`<section class="reviewServer"><b>${esc(p.node)}</b><small>${esc(p.address)} · ${p.online?"Online":"Offline · pending only"}</small>
      ${p.ops.map(o=>`<div>${opLine(o)}</div>`).join("")||"<p>Already matches. Verify and close the pending change.</p>"}</section>`).join("")}
    <div class="row wrap">${btn("dns-commit","Commit changes","check","primary")}${btn("close","Cancel")}</div>`);
}

async function dnsAction(op,id){
  const ui=dnsUI,info=ui.info,i=Number(id),row=info.records[i];
  if(op==="dns-seen")return showEvidence(row);
  if(op==="dns-tab"){ui.tab=id;return render(true)}
  if(op==="dns-more"){ui.limit+=100;$("#dnsMatrix").innerHTML=matrix();return}
  if(info.busy)throw new Error("Wait for Pi-hole Sync to finish.");
  switch(op){
    case "dns-refresh":case "dns-commit":{
      const commit=op==="dns-commit";
      await api("pihole",{action:commit?"commit":"refresh",revision:info.revision,token:ui.token});
      ui.token=null;
      if(commit){ui.ops=[];ui.picked.clear();$("#modal").close();notice("Commit started. See Backups & history for verification.")}
      return reload();
    }
    case "dns-add":return entryDialog();
    case "dns-edit":return entryDialog(row,i);
    case "dns-delete":return addDraft([dnsOp(row,"delete")]);
    case "dns-bulk":
      if(!ui.picked.size)throw new Error("Select records in the table first.");
      return addDraft(info.records.filter(r=>ui.picked.has(dnsKey(r))).map(r=>dnsOp(r,"delete")));
    case "dns-conflict":
      return showDialog(row.name,[row,...row.clashes].map(r=>`<p><b>${esc(r.kind)} · ${esc(r.value)}</b>
        <small>${esc(r.slots.map(s=>dnsSlotLabel(info,s)).join(" · "))}</small></p>`).join(""));
    case "dns-discard":ui.ops=[];return render(true);
    case "dns-undo":ui.ops.splice(i,1);$("#draft").innerHTML=draftPanel();return;
    case "dns-review":return reviewDNS("manual");
    case "dns-sync":return reviewDNS("sync");
    case "dns-retry":return reviewDNS("retry",i);
    case "dns-import":
      return showDialog("Import DNS records",`<p>Choose a UTF-8 CSV with Name, Type and Value columns, or a Pi-hole Sync CSV backup. Entries are staged as additions.</p>
        <input type="file" accept=".csv" id="dnsFile">${btn("dns-read","Stage CSV","plus","primary")}`);
    case "dns-read":{
      const file=$("#dnsFile").files[0];
      if(!file||file.size>4000000)throw new Error("Choose a CSV smaller than 4 MB.");
      const result=await api("pihole",{action:"import",csv:await file.text()});
      return addDraft(result.ops);
    }
    case "dns-restore":
      ui.restore=await api("pihole/"+i+"/records");
      return showDialog("Restore a record",ui.restore.length?`<label>Saved record<select id="restoreChoice">
        ${ui.restore.map((r,k)=>opt(k,dnsText(r))).join("")}</select></label>
        <p>Choose destinations in DNS records before you commit.</p>${btn("dns-stage-restore","Stage restore","plus","primary")}`:"<p>This backup was empty.</p>");
    case "dns-stage-restore":return addDraft([dnsOp(ui.restore[Number($("#restoreChoice").value)],"add")]);
  }
}

document.addEventListener("input",e=>{
  if(e.target.id==="dnsSearch"){
    dnsUI.picked.clear();dnsUI.term=e.target.value;dnsUI.limit=100;$("#dnsMatrix").innerHTML=matrix();
  }
});
document.addEventListener("change",e=>{
  const el=e.target,ui=dnsUI;
  if(el.dataset.write){
    ui.slots=[...document.querySelectorAll("#dnsServers [data-write]:checked")].map(x=>Number(x.dataset.write));
    return;
  }
  if(el.id==="dnsFilter"||el.id==="dnsAge"){ui.picked.clear();ui[el.id==="dnsAge"?"age":"filter"]=el.value;ui.limit=100}
  else if(el.matches("[data-pick], #dnsSelect")){
    const picks=el.id==="dnsSelect"?document.querySelectorAll("[data-pick]"):[el];
    for(const x of picks){
      const k=dnsKey(ui.info.records[Number(x.dataset.pick)]);
      if(el.checked)ui.picked.add(k);else ui.picked.delete(k);
    }
  }else return;
  const wrap=$("#dnsMatrix .tablebox"),offset=wrap?.scrollLeft||0;
  $("#dnsMatrix").innerHTML=matrix();
  const next=$("#dnsMatrix .tablebox");if(next)next.scrollLeft=offset;
});
