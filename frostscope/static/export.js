"use strict";

function exportDialog(initial) {
  const sets = {websites:"Websites", network:"Full network & map", ...(db.settings.services ? {services:"Service results"} : {}),
                runs:"Scan history", activity:"Activity"};
  const chosen = initial || "websites";
  showDialog("Export data", `<form id="export">
    <div class="pair"><label>Data<select name="report">${Object.entries(sets).map(([k,v])=>opt(k,v,chosen)).join("")}</select></label>
      <label>Format<select name="format">${opt("csv","CSV spreadsheet")}${opt("html","Standalone HTML")}</select></label></div>
    <div id="reportRows"></div>
    <div class="section columnTools"><b id="columnCount"></b><div class="row">
      ${btn("all-columns","All",null,"quiet")}${btn("no-columns","None",null,"quiet")}</div></div>
    <div id="reportColumns" role="group" aria-label="Columns to export"></div>
    <div class="row"><button class="primary" id="downloadReport">${icon("download")}<span>Download CSV</span></button>
    ${btn("close","Cancel")}</div>
  </form>`);
  $("#export").fromView = initial;
  reportOptions().catch(problem);
}

async function reportOptions() {
  const form = $("#export"), report = form.elements.report.value;
  const current = form.fromView === report;
  let choice = "";
  if (report === "websites") {
    const rows = {all:"All-time seen",online:"Online",unavailable:"Missed or offline",star:"Favorites",
                  named:"Named",unnamed:"Needs a name",excluded:"Excluded",historical:"Imported"};
    choice = `<label>Rows<select name="scope">${current?opt("view",`Current view (${num(visible.length)})`,"view"):""}
      ${Object.entries(rows).map(([k,v])=>opt(k,`${v} (${num(websiteSelection(k).length)})`)).join("")}</select></label>`;
  } else if (report === "network") {
    let groups=networkNets;
    if(!current){
      $("#downloadReport").disabled=true;
      const records=await api("network");
      if(!form.isConnected||form.elements.report.value!==report)return;
      groups=networkGroups(records,db.boundaries);
    }
    const net=current?(page==="devices"?deviceFilter.subnet:page==="unifi"?"all":mapSubnet):"all";
    const rows=current?(page==="unifi"?insightSelection():page==="devices"?filteredDevices():[]):[];
    choice = `${current&&snapshot?`<p>Saved view · ${esc(date(snapshot.ts))} · #${snapshot.run}</p>`:""}
      <label>Rows<select name="subnet">${rows.length?opt("view",`Current view (${num(rows.length)})`,"view"):""}
      ${subnetOptions(rows.length?"view":net,groups)}</select></label>`;
  } else if (report === "services") {
    const select = (name,label,items,value) => `<label>${label}<select name="${name}">${Object.entries(items)
      .map(([k,v])=>opt(k,v,value)).join("")}</select></label>`;
    choice = `<div class="pair">${select("kind","Service",serviceChoices(),current?serviceType:"all")}
      ${select("availability","Availability",availabilityNames,current?serviceState:"all")}</div>`;
  } else {
    choice = `<p>Includes the full ${report==="runs"?"scan history":"activity log"}.</p>`;
  }
  $("#reportRows").innerHTML = choice;
  $("#reportColumns").innerHTML = db.exportFields[report].map(c=>
    `<label><input name="column" type="checkbox" value="${esc(c)}" ${c==="Notes"?"":"checked"}>${esc(c === "Label"?"Custom name (Label)":c)}</label>`
  ).join("");
  updateColumnCount();
}

function websiteSelection(key) {
  if (key === "view") return visible;
  if (key === "all") return db.sites;
  return db.sites.filter(s=>matchesStatus(s,key));
}

function updateColumnCount(checked) {
  const inputs = Array.from(document.querySelectorAll("#reportColumns input"));
  if (checked !== undefined) inputs.forEach(el=>el.checked=checked);
  const count = inputs.filter(el=>el.checked).length;
  $("#columnCount").textContent = `Columns · ${count} of ${inputs.length}`;
  $("#downloadReport").disabled = !count;
  $("#modalError").textContent = "";
}

document.addEventListener("change", e=>{
  if (e.target.form?.id !== "export") return;
  if (e.target.name === "report") reportOptions().catch(problem);
  if (e.target.name === "column") updateColumnCount();
  if (e.target.name === "format") $("#downloadReport span").textContent = "Download " + e.target.value.toUpperCase();
});

async function downloadReport(form, data) {
  const {report, format, kind, availability, scope} = data;
  const columns = new FormData(form).getAll("column");
  const ids = report === "websites" && scope !== "all" ? websiteSelection(scope).map(s=>s.id) : undefined;
  const run = report==="network" && form.fromView===report?snapshot?.run:undefined;
  const addresses=data.subnet==="view"?(page==="unifi"?insightSelection():filteredDevices()).map(h=>h.ip):undefined;
  const blob = await api("export",{report,format,columns,ids,kind,availability,run,addresses,subnet:addresses?"all":data.subnet},true);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `frostscope-${report}${run?"-scan-"+run:""}.${format}`;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  $("#modal").close();
}
