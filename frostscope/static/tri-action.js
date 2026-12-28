"use strict";

const triLabel="Tips & Notes";
const triSources={web:"Website",service:"Service",dns:"Pi-hole DNS"};
const triCategories=["Issue","Improvement","Info"], triPriorities=["High","Medium","Low"];
const triTabs={tips:"Tips",notes:"Admin notes",reviewed:"Reviewed"};
function triDefaults(){return {items:[],tab:"tips",category:"",source:"",term:"",limit:40,jump:""}}
let triUI=triDefaults();

function noteButton(item,compact=true){
  if(!item?.triKey)return "";
  const label=item.hasNote?"Edit admin note":"Add admin note";
  return btn("tri-open",label,"tri-action","quiet noteButton"+(compact?" only":"")+(item.hasNote?" saved":""),item.triKey);
}
function triSelect(k,label,options,value,all=""){
  return `<select name="${k}" aria-label="${esc(label)}">
    ${all?opt("",all,value):""}${Object.entries(options).map(([k,t])=>opt(k,t,value)).join("")}</select>`;
}
const triOptions=items=>Object.fromEntries(items.map(item=>[item,item]));
const triApplies=(item,tab)=>tab==="notes"?!!item.note:item.tip&&item.tip.reviewed===(tab==="reviewed");
const triValue=(item,tab)=>tab==="notes"?item.note:item.tip;
function triMatches(items,ui){
  const text=ui.term.trim().toLowerCase();
  return items.filter(item=>{
    if(!triApplies(item,ui.tab)||ui.source&&ui.source!==item.source)return false;
    const record=triValue(item,ui.tab);
    if(ui.category&&ui.category!==record.category)return false;
    return !text||[item.subject,item.name,record.title,record.content,record.steps,record.evidence,record.link]
      .join(" ").toLowerCase().includes(text);
  }).sort((a,b)=>{
    const x=triValue(a,ui.tab),y=triValue(b,ui.tab);
    return triPriorities.indexOf(x.priority)-triPriorities.indexOf(y.priority)||
      triCategories.indexOf(x.category)-triCategories.indexOf(y.category)||
      (y.updated||b.checked||0)-(x.updated||a.checked||0)||a.subject.localeCompare(b.subject);
  });
}
function triBadge(record){
  return `<span class="pill tri${record.category}">${esc(record.category)}</span><small>${esc(record.priority)} priority</small>`;
}
function triNext(record){
  return `${record.steps?`<div class="triNext"><b>Next steps</b><p>${esc(record.steps)}</p></div>`:""}
    ${record.link?`<a class="triRef" href="${esc(record.link)}" target="_blank" rel="noopener noreferrer">Open reference ${icon("open",14)}</a>`:""}`;
}
function triHeading(item){
  const source=triSources[item.source];
  return `<div class="triTarget">
    <small>${esc(source)}${item.archived?" · Previous record":""}${item.name?" · "+esc(item.name):""}</small>
    <span class="mono">${esc(item.subject)}</span></div>`;
}
function triCard(item,tab){
  const record=triValue(item,tab), isNote=tab==="notes", stamp=isNote?record.updated:item.checked;
  const link=item.archived?"":item.site?`<a href="#site/${item.site}">Website details ${icon("arrow",14)}</a>`:
    btn("tri-source",item.source==="dns"?"Pi-hole Sync":"Services","arrow","quiet",item.key);
  const edit=item.archived?btn("tri-delete","Delete note","ban","danger",item.key):
    noteButton({triKey:item.key,hasNote:!!item.note},false);
  const decision=isNote?"":btn("tri-review",record.reviewed?"Reopen":"Mark reviewed",record.reviewed?"sync":"check","",item.key);
  return `<article class="panel triCard" data-anchor="${item.key}">
    <div class="row wrap">${triBadge(record)}${stamp?`<small class="triDate">${isNote?"Saved":"Checked"} ${esc(date(stamp))}</small>`:""}</div>
    <h2>${esc(record.title||"Admin note")}</h2>
    ${triHeading(item)}
    <p>${esc(isNote?record.content:record.evidence)}</p>${triNext(record)}
    <div class="row wrap triFooter">${link}${edit}${decision}</div></article>`;
}
function triResults(){
  const ui=triUI,items=triMatches(ui.items,ui);
  const clear=ui.term||ui.category||ui.source;
  const headings={tips:"No open tips",notes:"No admin notes yet",reviewed:"No reviewed tips"};
  $("#triCount").textContent=num(items.length)+(items.length===1?" result":" results");
  $("#triRows").innerHTML=items.length?
    `<div class="triCards">${items.slice(0,ui.limit).map(item=>triCard(item,ui.tab)).join("")}</div>
      ${items.length>ui.limit?btn("tri-more","Show more","plus"):""}`:
    empty(clear?"No matching records":headings[ui.tab],clear?"Try another search or filter.":
      ui.tab==="notes"?"Add a note to an exact website, service or DNS record.":
      ui.tab==="tips"?"Tips appear when a saved result matches a recommendation.":"Reviewed tips stay here while the same condition remains.");
}

async function triView(){
  const ui=triUI,items=await api("tri-action");
  if(ui!==triUI||!db||page!=="tri-action")return "";
  ui.items=items;
  const sources=Object.fromEntries(Object.entries(triSources).filter(([k])=>
    k==="web"||k==="service"&&db.settings.services||k==="dns"&&db.settings.pihole));
  if(!Object.hasOwn(sources,ui.source))ui.source="";
  const tabs=Object.entries(triTabs).map(([k,label])=>`<button type="button" data-do="tri-tab"
    data-id="${k}" aria-pressed="${ui.tab===k}">${label} · ${num(items.filter(i=>triApplies(i,k)).length)}</button>`).join("");
  return heading(triLabel,"Recommendations from saved results and your admin notes.",
    `<div class="row wrap">${btn("tri-refresh","Refresh","sync","only")}${btn("tri-new","Add note","plus","primary")}</div>`)+
    `<div class="section wrap"><div class="logSources triTabs">${tabs}</div><small id="triCount" aria-live="polite"></small></div>
    <div class="toolbar" id="triFilters"><div class="search">${icon("search")}<input type="search" aria-label="Search tips and notes"
      id="triSearch" placeholder="Search names, addresses or notes" value="${esc(ui.term)}"></div>
      ${triSelect("category","Category",triOptions(triCategories),ui.category,"All categories")}
      ${triSelect("source","Record type",sources,ui.source,"All records")}</div>
    <div id="triRows"></div>`;
}

function triPicker(){
  const rows=$("#triPicker").records,term=$("#triLookup").value.trim().toLowerCase();
  const matches=rows.filter(i=>[triSources[i.source],i.subject,i.name].join(" ").toLowerCase().includes(term));
  $("#triPicker").innerHTML=matches.slice(0,60).map(i=>
    `<button type="button" data-do="tri-open" data-id="${i.key}">${triHeading(i)}${icon("arrow",15)}</button>`
  ).join("")+(matches.length>60?`<p>Showing 60 of ${num(matches.length)}. Narrow your search for more.</p>`:"")||
    "<p>No matching records.</p>";
}
function triEditor(item){
  const {key,note,tip}=item,defaults=note||tip||{category:"Info",priority:"Low"};
  return `${triHeading(item)}${tip?`<details class="triAdvice"><summary>${esc(tip.title)}</summary>
    <p>${esc(tip.evidence)}</p>${triNext(tip)}</details>`:""}
    <form id="triEdit" data-key="${key}" data-revision="${note?.revision||""}" autocomplete="off">
      <div class="pair">
        <label>Category${triSelect("category","Category",triOptions(triCategories),defaults.category)}</label>
        <label>Priority${triSelect("priority","Priority",triOptions(triPriorities),defaults.priority)}</label>
      </div>
      ${textField("title","Title",note?.title||"", 'maxlength="120" placeholder="Optional"')}
      <label>Admin note<textarea rows="4" name="content" maxlength="1000" required>${esc(note?.content||"")}</textarea></label>
      <details ${note?.steps||note?.link?"open":""}><summary>Next steps and reference</summary>
        <label>Next steps<textarea rows="3" name="steps" maxlength="1500">${esc(note?.steps||"")}</textarea></label>
        ${textField("link","Reference link",note?.link||"", 'type="url" placeholder="https://" maxlength="1024"')}
      </details>
      <div class="row wrap triFooter"><button class="primary">Save note</button>${btn("close","Cancel")}
        ${note?btn("tri-delete","Delete note","ban","quiet danger",key):""}</div>
    </form>`;
}
async function triUpdate(key,data,message){
  const restore=rememberPosition();
  await api("tri-action/"+key,data);
  $("#modal").close();
  if(page==="tri-action"&&data.action==="save"){
    triUI.tab="notes";triUI.term=triUI.category=triUI.source="";
  }
  await reload();
  restore();
  notice(message);
}
async function triAction(op,id){
  if(op==="tri-refresh")return reload();
  if(op==="tri-tab"){triUI.tab=id;triUI.limit=40;return render(true)}
  if(op==="tri-more"){triUI.limit+=40;return triResults()}
  if(op==="tri-new"){
    const rows=await api("tri-action?picker=1");
    if(!db||page!=="tri-action")return;
    showDialog("Choose a record",`<label>Search records<input type="search" id="triLookup" placeholder="Name, IP, port or DNS value"></label><div id="triPicker"></div>`);
    $("#triPicker").records=rows;
    triPicker();
    $("#triLookup").focus();
    return;
  }
  if(op==="tri-open"){
    const current=page;
    const item=await api("tri-action/"+id);
    if(!db||page!==current)return;
    if(item.archived)throw new Error(`This record has changed. Find its previous note in ${triLabel}.`);
    showDialog(item.note?"Edit admin note":"Add admin note",triEditor(item));
    return;
  }
  const item=triUI.items.find(i=>i.key===id);
  if(op==="tri-source"&&item){
    triUI.jump=id;
    if(item.source==="dns"){
      dnsUI.tab="records";dnsUI.term=item.subject.split(" · ")[0];dnsUI.age=dnsUI.filter="all";
      return go("dns");
    }
    serviceType=item.kind;serviceState="all";
    return go("services");
  }
  if(asking)return;
  asking=true;
  try{
    if(op==="tri-review"&&item?.tip){
      const {token,reviewed}=item.tip;
      await triUpdate(id,{action:"review",token,reviewed:!reviewed},reviewed?"Tip reopened":"Marked reviewed");
    }
    if(op==="tri-delete"){
      const revision=$("#modal[open] #triEdit")?.dataset.revision||item?.note?.revision;
      if(revision&&confirm("Delete this admin note and its next steps?")){
        await triUpdate(id,{action:"delete",revision},"Note deleted");
      }
    }
  }finally{asking=false}
}
function triFocus(){
  if(!triUI.jump)return;
  const key=triUI.jump;
  triUI.jump="";
  const button=$(`#page [data-do="tri-open"][data-id="${CSS.escape(key)}"]`);
  if(!button)return notice("The original record is no longer in this view.");
  button.scrollIntoView({block:"center",inline:"nearest"});
  button.focus({preventScroll:true});
  button.closest("tr")?.classList.add("triSelected");
}
document.addEventListener("input",e=>{
  if(e.target.id==="triSearch"){triUI.term=e.target.value;triUI.limit=40;triResults()}
  if(e.target.id==="triLookup")triPicker();
});
document.addEventListener("change",e=>{
  if(e.target.closest("#triFilters")&&["category","source"].includes(e.target.name)){
    triUI[e.target.name]=e.target.value;triUI.limit=40;triResults();
  }
});
