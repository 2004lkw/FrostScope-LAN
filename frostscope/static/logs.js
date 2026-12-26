"use strict";

const logSources = {combined:"Combined",application:"Application",scanner:"Scanner"};
const logLevels = {all:"All levels",info:"Info",warning:"Warning",error:"Error"};
let refreshLogs = async()=>{};

function logsView() {
  const controls = `<div class="row wrap">
    <button id="refreshLogs" type="button">${icon("sync")} Refresh</button>
    <a id="exportLogs" class="button" download>${icon("download")} Export CSV</a></div>`;
  return heading("Logs","Review application events and scan progress together or by source.",controls) +
    `<section id="logViewer" class="panel">
      <div class="logControls">
        <div role="group" aria-label="Log source" class="logSources">
          ${Object.entries(logSources).map(([key,name])=>
            `<button type="button" data-source="${key}">${name}</button>`).join("")}
        </div>
        <div class="search">${icon("search")}
          <input type="search" id="logQuery" placeholder="Search messages or scan #" aria-label="Search logs" maxlength="120">
        </div>
        <select id="logLevel" aria-label="Filter by level">
          ${Object.entries(logLevels).map(([key,name])=>opt(key,name,"all")).join("")}
        </select>
      </div>
      <div class="logStatus">
        <small id="logSummary" role="status">Loading logs…</small>
        <label><input type="checkbox" id="logLive" checked> Live updates</label>
      </div>
      <div id="logRows"></div>
      <div class="logPages">
        <button id="logNewer" type="button" hidden>${icon("back")} Newer</button>
        <button id="logOlder" type="button" hidden>Older ${icon("arrow")}</button>
      </div>
    </section>`;
}

function logEntry(row) {
  const timestamp = new Date(row.ts*1000);
  const time = timestamp.toLocaleTimeString(undefined,{timeStyle:"medium"});
  const day = timestamp.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});
  const scan = row.run && db.runs.some(r=>r.id===row.run)
    ? btn("run",`Scan #${row.run}`,null,"quiet logScan",row.run)
    : row.run ? `<span class="logScan">Scan #${num(row.run)}</span>` : "";
  return `<div class="logEntry" data-anchor="log-${row.id}">
    <time datetime="${timestamp.toISOString()}">${esc(time)}<small>${esc(day)}</small></time>
    <span class="logLevel ${esc(row.level)}"><i></i>${esc(logLevels[row.level])}</span>
    <span class="logSource ${esc(row.source)}">${esc(logSources[row.source])}</span>
    <div class="logMessage">${scan}${esc(row.message)}</div>
  </div>`;
}

async function openLogs(initial) {
  const viewer = $("#logViewer"), query = $("#logQuery"), level = $("#logLevel");
  const live = $("#logLive"), summary = $("#logSummary"), output = $("#logRows");
  const newer = $("#logNewer"), older = $("#logOlder"), reload = $("#refreshLogs");
  const buttons = Array.from(viewer.querySelectorAll("[data-source]"));
  let source = Object.hasOwn(logSources,initial) ? initial : "combined";
  let cursor = [null], last, request = 0, timer, prior;
  async function load(background=false) {
    if(!viewer.isConnected || !db)return;
    const id = ++request;
    const filter = new URLSearchParams({source,level:level.value,q:query.value.trim()});
    $("#exportLogs").href = "/api/logs.csv?" + filter;
    if(cursor.at(-1))filter.set("before",cursor.at(-1));
    buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.source===source)));
    try {
      const {items,more,limit} = await api("logs?"+filter);
      if(id!==request || !viewer.isConnected || !db)return;
      if(background&&(!live.checked||livePaused()))return;
      const key = `${filter}:${items[0]?.id}:${items.at(-1)?.id}:${items.length}`;
      const restore=background&&key!==prior&&rememberPosition();
      if(key!==prior){
        output.innerHTML = items.length ? items.map(logEntry).join("") :
          empty("No log entries",query.value||level.value!=="all"?"Try another search or level.":"New events will appear here.");
        prior=key;
      }
      last=items.at(-1)?.id;
      older.hidden=!more;
      newer.hidden=cursor.length===1;
      const position = cursor.length>1?`Page ${cursor.length} · `:"";
      summary.textContent = `${position}${items.length} ${items.length===1?"entry":"entries"} · Newest first · Up to ${num(limit)} retained`;
      if(restore)restore();
    } catch(err) {
      if(id===request && viewer.isConnected)summary.textContent=err.message;
    }
  }
  function reset() {
    clearTimeout(timer);
    cursor=[null];
    return load();
  }
  buttons.forEach(button=>button.onclick=()=>{source=button.dataset.source;reset()});
  level.onchange=reset;
  query.oninput=()=>{clearTimeout(timer);request++;timer=setTimeout(reset,220)};
  live.onchange=()=>{if(live.checked)reset()};
  reload.onclick=reset;
  older.onclick=()=>{
    if(!last)return;
    cursor.push(last);live.checked=false;load();viewer.scrollIntoView({block:"start"});
  };
  newer.onclick=()=>{
    if(cursor.length>1)cursor.pop();
    load();viewer.scrollIntoView({block:"start"});
  };
  refreshLogs=async()=>{if(live.checked && !document.getSelection()?.toString() && !livePaused())await load(true)};
  await reset();
}
