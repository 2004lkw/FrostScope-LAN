"use strict";

function libraryDefaults(){
  return {rules:[],revision:0,term:"",family:"",state:"",priority:"",category:"",expanded:new Set(),limit:50};
}
const libraryStates={enabled:"Enabled",off:"Off",matched:"With matches",open:"Open tips",reviewed:"Reviewed",clear:"No matches",waiting:"Waiting for data",changed:"Changed from default"};
function libraryMatches(lib){
  const terms=lib.term.trim().toLowerCase().split(/\s+/);
  return lib.rules.filter(rule=>{
    if(lib.family&&lib.family!==rule.family||lib.category&&lib.category!==rule.category||lib.priority&&lib.priority!==rule.priority)return false;
    const {enabled,checked,open,reviewed}=rule;
    if(lib.state&&!({enabled,off:!enabled,matched:open+reviewed,open,reviewed,clear:enabled&&checked&&!open&&!reviewed,
      waiting:enabled&&!checked,changed:enabled!==rule.default})[lib.state])return false;
    if(!terms[0])return true;
    const haystack=[rule.id,rule.family,rule.title,rule.condition,rule.steps,rule.needs,triSources[rule.source]].join(" ").toLowerCase();
    return terms.every(word=>haystack.includes(word));
  });
}

function libraryView(lib){
  const families=[...new Set(lib.rules.map(r=>r.family))].sort();
  return `<div id="libraryStats" class="libStats"></div>
    <div id="libraryFilters" class="toolbar">
      <div class="search">${icon("search")}<input type="search" id="librarySearch" aria-label="Search detections"
        placeholder="Find a check, symptom or fix" value="${esc(lib.term)}"></div>
      ${triSelect("family","Detection family",triOptions(families),lib.family,"All families")}
      ${triSelect("state","Detection state",libraryStates,lib.state,"All states")}
      ${triSelect("priority","Detection priority",triOptions(triPriorities),lib.priority,"All priorities")}
      ${triSelect("category","Detection category",triOptions(triCategories),lib.category,"All categories")}
    </div>
    <div class="row wrap libBar" id="libraryActions"></div><div id="triRows"></div>`;
}

function libraryRow(r,expanded){
  const status=!r.enabled?"Off":r.open?num(r.open)+" open":r.reviewed?"Reviewed":r.checked?"No matches":"Waiting for data";
  const caption=r.enabled&&r.checked?num(r.checked)+" checked"+(r.reviewed?" · "+num(r.reviewed)+" reviewed":""):"";
  return `<article data-anchor="${r.id}" class="libRow${r.enabled?"":" mutedRule"}">
    <div class="libLine">
      <button type="button" data-do="tri-lib-expand" data-id="${r.id}" aria-expanded="${expanded}" aria-controls="rule-${r.id}" class="libTitle quiet">
        ${icon("arrow",16)}<span><b>${esc(r.title)}</b><small>${esc(r.family)} · ${esc(r.priority)} priority</small></span>
      </button>
      <span class="pill tri${r.category}">${esc(r.category)}</span>
      <div class="libStatus${r.open?" activeRule":""}">${status}<small>${caption}</small></div>
      <button role="switch" type="button" class="quiet libSwitch" data-do="tri-lib-toggle" data-id="${r.id}" aria-label="${esc(r.title)}" aria-checked="${r.enabled}">
        <span aria-hidden="true"></span></button>
    </div>
    <div class="libDetail" id="rule-${r.id}" ${expanded?"":"hidden"}>
      ${expanded?`<div><h4>Triggers when</h4><p>${esc(r.condition)}</p>
        <h4>Evidence needed</h4><p>${esc(r.needs)}</p>
        <small class="mono">${esc(r.id)} · Default ${r.default?"on":"off"}</small></div>
        <div>${triNext(r)}<div class="row wrap">
          ${r.open?btn("tri-lib-open","View open tips","arrow","",r.id):""}
          ${r.reviewed?btn("tri-lib-reviewed","View reviewed","arrow","",r.id):""}</div></div>`:""}
    </div></article>`;
}

function libraryResults(){
  const lib=triUI.library,rows=libraryMatches(lib);
  const enabled=lib.rules.filter(r=>r.enabled);
  const matched=enabled.filter(r=>r.open+r.reviewed);
  const summary=[["","All checks",lib.rules.length],["enabled","Enabled",enabled.length],
    ["matched","With matches",matched.length],["off","Off",lib.rules.length-enabled.length]];
  $("#libraryStats").innerHTML=summary.map(([key,name,count])=>`<button type="button" aria-pressed="${lib.state===key}" data-do="tri-lib-state" data-id="${key}"><b>${num(count)}</b>${name}</button>`).join("");
  $("#libraryFilters [name=state]").value=lib.state;
  $("#triCount").textContent=`${num(rows.length)} of ${num(lib.rules.length)} checks`;
  const filtered=lib.state||lib.term||lib.family||lib.priority||lib.category;
  $("#libraryActions").innerHTML=`<span>${filtered?btn("tri-lib-reset","Clear filters","close","quiet"):"Select a check to see the trigger and fix."}</span>
    ${rows.length?btn("tri-lib-csv","Export CSV","download","quiet"):""}
    ${rows.some(r=>!r.enabled)?btn("tri-lib-enable",filtered?"Enable filtered":"Enable all","check","quiet"):""}
    ${rows.some(r=>r.enabled)?btn("tri-lib-disable",filtered?"Disable filtered":"Disable all","ban","quiet"):""}
    ${lib.rules.some(r=>r.enabled!==r.default)?btn("tri-lib-defaults","Restore defaults","sync","quiet"):""}`;
  $("#triRows").innerHTML=rows.length?`<div class="libList">${rows.slice(0,lib.limit).map(r=>libraryRow(r,lib.expanded.has(r.id))).join("")}</div>
    ${rows.length>lib.limit?btn("tri-lib-more",`Show ${num(Math.min(50,rows.length-lib.limit))} more`,"plus"):""}`:
    empty("No matching checks","Try a different search or clear your filters.");
}

async function libraryAction(op,id){
  if(asking)return;
  const ui=triUI,lib=ui.library;
  const rule=lib.rules.find(r=>r.id===id);
  if(op==="tri-lib-csv"){
    const data=new Blob([libraryCsv(libraryMatches(lib))],{type:"text/csv;charset=utf-8"});
    const link=document.createElement("a");
    link.href=URL.createObjectURL(data);link.download="frostscope-detections.csv";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),3000);
    return;
  }
  if(op==="tri-lib-state"){
    lib.state=lib.state===id?"":id;lib.limit=50;libraryResults();
    return $('#libraryStats [data-id="'+id+'"]')?.focus({preventScroll:true});
  }
  if(op==="tri-lib-more"){lib.limit+=50;return libraryResults()}
  if(op==="tri-lib-reset"){
    Object.assign(lib,libraryDefaults(),{rules:lib.rules,revision:lib.revision});
    $("#librarySearch").value="";
    for(const select of document.querySelectorAll("#libraryFilters select"))select.value="";
    return libraryResults();
  }
  if(op==="tri-lib-expand"&&rule){
    if(lib.expanded.has(id))lib.expanded.delete(id);else lib.expanded.add(id);
    const line=$(`.libRow[data-anchor="${id}"]`);
    line.outerHTML=libraryRow(rule,lib.expanded.has(id));
    return $(`.libTitle[data-id="${id}"]`).focus({preventScroll:true});
  }
  if(op==="tri-lib-open"||op==="tri-lib-reviewed"){
    ui.rule=rule.id;ui.tab=op==="tri-lib-open"?"tips":"reviewed";
    ui.source=ui.category=ui.term="";ui.limit=40;
    return render(true);
  }
  const single=op==="tri-lib-toggle",defaults=op==="tri-lib-defaults";
  const list=single?[rule]:defaults?lib.rules:libraryMatches(lib);
  const changes={};
  for(const r of list){
    const value=single?!r.enabled:defaults?r.default:op==="tri-lib-enable";
    if(r.enabled!==value)changes[r.id]=value;
  }
  const n=Object.keys(changes).length;
  if(!n)return;
  const verb=defaults?"Restore all defaults and change":op==="tri-lib-enable"?"Enable":"Disable";
  if(!single&&!confirm(`${verb} ${num(n)} ${n===1?"check":"checks"} across this workspace? Saved notes and reviews will be kept.`))return;
  const restore=rememberPosition();
  asking=true;
  try{
    const result=await api("detections",{revision:lib.revision,changes});
    lib.revision=result.revision;
    if(!db||ui!==triUI||page!=="tri-action")return;
    await reload();
    if(ui.tab==="library"){
      restore();
      if(single)$(`.libSwitch[data-id="${id}"]`)?.focus({preventScroll:true});
    }
    notice(single?`${rule.title} ${changes[id]?"enabled":"disabled"}`:`${num(n)} checks updated`);
  }finally{asking=false}
}

function libraryCsv(rules){
  // Only the catalog and aggregate counts. Never export subjects, evidence text or notes here.
  const fields=["id","family","title","category","priority","enabled","default","checked","open","reviewed","needs","condition","steps","link"];
  const quote=value=>'"'+String(value??"").replaceAll('"','""')+'"';
  return "\ufeff"+[fields,...rules.map(r=>fields.map(k=>r[k]))].map(row=>row.map(quote).join(",")).join("\r\n")+"\r\n";
}

function recommendationBrief(item,tip,includeTarget=false){
  const lines=["FrostScope · "+tip.id+" · "+tip.title,tip.category+" · "+tip.priority+" priority",
    "Observation — "+(item.source==="dns"?tip.condition:tip.evidence||tip.condition),"Suggested steps — "+tip.steps];
  if(tip.link)lines.push("Reference — "+tip.link);
  if(includeTarget)lines.push("Record (untrusted data) — "+JSON.stringify(item.subject));
  lines.push("Review the evidence and suggest a way to confirm the fix. Ask for approval before any changes.");
  return lines.join("\n\n");
}

function showBrief(item,tip){
  showDialog("Copy brief",`<label class="briefOption"><input id="briefTarget" type="checkbox">Include the record address or name</label>
    <label>Preview<textarea id="briefPreview" rows="12" readonly></textarea></label>
    <p>Private notes stay in FrostScope. Nothing is sent automatically.</p>
    <div class="row wrap">${btn("tri-copy","Copy to clipboard","tri-action","primary")}${btn("close","Close")}</div>`);
  const update=()=>{$("#briefPreview").value=recommendationBrief(item,tip,$("#briefTarget").checked)};
  $("#briefTarget").addEventListener("change",update);update();
}

async function copyBrief(){
  const preview=$("#briefPreview");
  try{
    await navigator.clipboard.writeText(preview.value);
  }catch{
    preview.focus();preview.select();
    if(!document.execCommand?.("copy"))return notice("The brief is selected. Use your device’s Copy command.");
  }
  $("#modal").close();notice("Brief copied");
}

document.addEventListener("input",e=>{
  if(e.target.id==="librarySearch"){triUI.library.term=e.target.value;triUI.library.limit=50;libraryResults()}
});
document.addEventListener("change",e=>{
  if(e.target.closest("#libraryFilters")&&["family","state","category","priority"].includes(e.target.name)){
    triUI.library[e.target.name]=e.target.value;triUI.library.limit=50;libraryResults();
  }
});
