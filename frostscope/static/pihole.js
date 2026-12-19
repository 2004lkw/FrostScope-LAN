"use strict";

function downloads(id){
  return `<a href="/api/pihole/${id}.csv" download>CSV</a> · <a href="/api/pihole/${id}.json" download>JSON</a>`;
}

function serverCard(n,info){
  const r=info.results?.[n.address];
  const adds=r?.additions?[...r.additions.hosts,...r.additions.cnameRecords]:[];
  return `<article class="card dnsServer" data-slot="${n.slot}">
    <div class="row"><span class="avatar tint${n.slot%5}">${icon("dns")}</span>
      <div><h3>${esc(n.node)}</h3><small>${esc(n.address)}</small></div></div>
    <small>${n.auth==="none"?"No authentication":"Password"}${n.fingerprint?" · Pinned certificate":""}</small>
    <p class="${r?.error?"error":""}">${esc(r?.error||(!r?"Awaiting comparison":`${r.count} records · ${r.added??adds.length} ${r.added?"added":"missing"}`))}</p>
    ${adds.length?`<details><summary>${r.added?"Added":"Proposed"} entries</summary><pre>${esc(adds.join("\n"))}</pre></details>`:""}
    ${n.last?`<small>Saved ${date(n.last.ts)} · ${downloads(n.last.id)}</small>`:""}
    ${info.busy?"":`<div class="row wrap dnsActions">
      ${btn("server-test","Test","activity","",n.slot)}
      ${btn("server-edit","Edit","settings","",n.slot)}
      ${btn("server-remove","Remove","", "quiet danger",n.slot)}</div>`}
  </article>`;
}

async function dns(){
  const info=await api("pihole"), nodes=info.nodes;
  const actions=info.busy?`<span class="pill">Checking servers…</span>`:
    nodes.length?`<div class="row wrap">${btn("refresh","Fetch & compare","download")}
    ${nodes.length>1?btn("sync","Sync now","sync","primary"):""}</div>`:"";
  return heading("Pi-hole Sync","Compare and merge local DNS records across Pi-hole v6 servers.",actions)+`
    <section id="dnsServers" aria-busy="${info.busy}" data-revision="${esc(info.revision)}">
      <div class="section"><div><h2>Servers <small>${nodes.length}</small></h2>
        ${info.time?`<small>Last comparison · ${date(info.time)}</small>`:""}</div>
        ${info.revision&&!info.busy&&nodes.length<16?btn("server-add","Add server","plus",nodes.length?"":"primary"):""}
      </div>
      ${info.error?`<p class="error">${esc(info.error)}</p>`:""}
      ${info.revision==="stack"?`<p>Using servers from your stack. The first save or removal moves the list into Pi-hole Sync.</p>`:""}
      ${nodes.length?`<div class="cards">${nodes.map(n=>serverCard(n,info)).join("")}</div>`:
        info.revision?`<div class="panel dnsEmpty">${icon("dns",30)}<h3>Connect your first Pi-hole</h3>
          <p>Add a server to download its local DNS records. Add another to compare and sync.</p></div>`:""}
      ${nodes.length?`<details><summary>How sync works</summary>
        <p>Fetch & compare saves a copy without changing DNS. Sync now backs up each online server and adds missing A, AAAA and CNAME records in both directions. It skips offline servers and conflicts. Deletions stay local.</p></details>`:""}
    </section>
    ${info.time&&nodes.length>1?`<section class="panel"><h2>Conflicts (${info.conflicts?.length||0})</h2>
      ${(info.conflicts||[]).map(c=>`<details open><summary>${esc(c.name)}</summary>${c.values.map(s=>`<p>${esc(s.address)} · ${esc(s.value)}</p>`).join("")}</details>`).join("")||"<p>No unresolved conflicts reported.</p>"}
      ${info.conflicts?.length?"<small>Resolve conflicting names in Pi-hole, then compare again.</small>":""}</section>`:""}
    ${info.backups.length?`<section class="panel dnsDownloads"><h2>Saved DNS downloads</h2><p>Saved copies remain available when a server goes offline or is removed.</p>
      ${info.backups.map(b=>`<div class="event"><div><b>${esc(b.node)}</b> · ${esc(b.reason)}<small>${date(b.ts)} · ${esc(b.address)}</small></div><div>${downloads(b.id)}</div></div>`).join("")}</section>`:""}`;
}

function serverDialog(n,revision){
  showDialog(n?"Edit Pi-hole server":"Add Pi-hole server",`
    <form id="dnsServerForm" data-slot="${n?.slot||""}" data-revision="${esc(revision)}" autocomplete="off">
      <fieldset>
        <label>Server name <input name="node" autofocus maxlength="80" value="${esc(n?.node)}" placeholder="Optional, e.g. Office"></label>
        <label>IP address or URL<input name="address" value="${esc(n?.address)}" required placeholder="192.168.50.2 or https://192.168.50.2:8443" spellcheck="false" autocapitalize="off"></label>
        <label>Authentication<select name="auth">
          ${opt("password","Password",n?.auth)}${opt("none","No authentication",n?.auth)}</select></label>
        <label id="dnsPassword">Pi-hole password<input type="password" name="password" autocomplete="new-password" maxlength="1024"
          placeholder="${n?.auth==="password"?"Leave blank to keep the saved password":"Pi-hole or application password"}"></label>
        <small id="dnsAuthHint"></small>
        <details id="dnsTLS" ${n?.fingerprint?"open":""}><summary>Certificate fingerprint (optional)</summary>
          <label>Verified SHA-256 fingerprint<input name="fingerprint" value="${esc(n?.fingerprint)}" spellcheck="false" autocomplete="off"></label></details>
        <p id="dnsTestResult" role="status"></p>
        <div class="row wrap">${btn("server-test","Test connection","activity")}
          <button class="primary">${icon("check")}Save server</button></div>
      </fieldset>
    </form>`);
  const f=$("#dnsServerForm"), fields=f.elements;
  const showAuth=()=>{
    const anon=fields.auth.value==="none", tls=/^https:\/\//i.test(fields.address.value.trim());
    $("#dnsPassword").hidden=fields.password.disabled=anon;
    if(anon)fields.password.value="";
    fields.password.required=!anon&&n?.auth!=="password";
    $("#dnsTLS").hidden=fields.fingerprint.disabled=!tls;
    $("#dnsAuthHint").textContent=anon?
      "Use only if this Pi-hole already allows access without a password."+
      (n?.auth==="password"?" Saving clears its password from FrostScope.":""):
      "Pi-hole v6 needs no username. Sync requires permission to write DNS settings."+
      (n?.auth==="password"?" Re-enter the password if you change the address or fingerprint.":"")+
      (tls&&location.protocol==="https:"?"":" HTTP sends passwords unencrypted.");
    $("#dnsTestResult").textContent=$("#modalError").textContent="";
  };
  f.addEventListener("input",showAuth);
  showAuth();
}

async function submitServer(f,test=false){
  if(!f.reportValidity()||f.querySelector("fieldset").disabled)return;
  const data=Object.fromEntries(new FormData(f)), status=$("#dnsTestResult");
  if(f.dataset.slot)data.slot=Number(f.dataset.slot);
  data.revision=f.dataset.revision;
  data.fingerprint??="";
  data.action=test?"test":"save";
  $("#modalError").textContent="";
  status.textContent=test?"Testing DNS read access…":"Saving…";
  const fields=f.querySelector("fieldset");
  fields.disabled=true;
  try{
    const result=await api("pihole/servers",data);
    if(test){
      status.textContent=`Connected · ${num(result.count)} records. No DNS changes made.`;
    }else{
      if(f.isConnected)$("#modal").close();
      notice("Pi-hole server saved");
      await reload();
    }
  }catch(error){
    status.textContent="";
    if(f.isConnected&&$("#modal").open)$("#modalError").textContent=error.message;
    else notice(error.message,true);
  }finally{fields.disabled=false}
}

async function serverAction(op,id){
  if(op==="server-test"&&!id)return submitServer($("#dnsServerForm"),true);
  const section=$("#dnsServers"),revision=section.dataset.revision;
  if(op==="server-add")return serverDialog(null,revision);
  const slot=Number(id);
  if(op==="server-test"){
    const result=await api("pihole/servers",{action:"test",slot,revision});
    notice(`Connected · ${num(result.count)} records. No DNS changes made.`);
    return;
  }
  const info=await api("pihole"),node=info.nodes.find(n=>n.slot===slot);
  if(!section.isConnected)return;
  if(!node||info.revision!==revision){
    await reload();
    throw new Error("The server list changed. Review the updated list.");
  }
  if(op==="server-edit")return serverDialog(node,revision);
  if(confirm(`Remove ${node.node} (${node.address}) from Pi-hole Sync? Saved DNS downloads and records on the server will stay intact.`)){
    await api("pihole/servers",{action:"remove",slot,revision});
    await reload();notice("Server removed from Pi-hole Sync");
  }
}
