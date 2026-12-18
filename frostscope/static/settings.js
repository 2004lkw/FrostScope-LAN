"use strict";

function scheduleLabel(c) {
  if (!c.scheduled) return "Schedule off";
  if (c.schedule_mode === "calendar") {
    const days = c.schedule_days === 1 ? "day" : `${c.schedule_days} days`;
    return `Every ${days} at ${c.schedule_time} · ${c.schedule_zone}`;
  }
  const parts = [[Math.floor(c.interval / 60), "h"], [c.interval % 60, "m"], [c.interval_seconds, "s"]];
  return "Every " + parts.filter(([n]) => n).map(([n, unit]) => n + unit).join(" ");
}

function nextScan(ts) {
  if (ts * 1000 < Date.now()) return "Next scan shortly";
  const when = new Date(ts * 1000);
  const today = when.toDateString() === new Date().toDateString();
  const fmt = {hour: "numeric", minute: "2-digit"};
  if (db.settings.schedule_mode === "interval" && db.settings.interval_seconds) fmt.second = "2-digit";
  if (!today) Object.assign(fmt, {month: "short", day: "numeric"});
  return "Next scan " + when.toLocaleString(undefined, fmt);
}

function schedulePanel(c) {
  const calendar = c.schedule_mode === "calendar";
  const local = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const zone = c.schedule_zone || local;
  const zones = new Set([local, "UTC", zone, ...(Intl.supportedValuesOf?.("timeZone") || [])]);
  const unit = (key, title, n, min, max) =>
    textField(key, title, n, `type="number" min="${min}" max="${max}" step="1" required`);
  return `<section class="panel" id="schedulePanel"><h2>Schedule</h2>
    ${toggle("scheduled","Automatic scans")}
    <div class="scheduleModes" role="group" aria-label="Schedule type">
      <label><input name="schedule_mode" type="radio" value="interval" ${calendar?"":"checked"}>Interval</label>
      <label><input name="schedule_mode" type="radio" value="calendar" ${calendar?"checked":""}>Days &amp; time</label>
    </div>
    <fieldset id="intervalInputs" ${calendar?"hidden disabled":""}>
      <legend>Repeat every</legend>
      <div class="duration">
        ${unit("hours","Hours",Math.floor(c.interval/60),0,720)}
        ${unit("minutes","Minutes",c.interval%60,0,59)}
        ${unit("interval_seconds","Seconds",c.interval_seconds,0,59)}
      </div>
    </fieldset>
    <fieldset id="calendarInputs" ${calendar?"":"hidden disabled"}>
      <div class="calendarTime">${unit("schedule_days","Every (days)",c.schedule_days,1,365)}
        ${textField("schedule_time","At",c.schedule_time,'type="time" required')}</div>
      <label>Time zone<select name="schedule_zone">${[...zones].map(z=>opt(z,z,zone)).join("")}</select></label>
    </fieldset>
    <div class="scanLimits">
      ${unit("misses","Misses before offline",c.misses,1,10)}
      ${unit("timeout","Timeout (ms)",c.timeout,250,5000)}
      ${unit("workers","Concurrent checks",c.workers,1,48)}
    </div></section>`;
}

function serviceChoices() {
  const choices = {all:"All services"};
  for (const s of db.serviceCatalog) {
    if (s.history || db.settings.service_checks[s.kind]?.enabled) choices[s.kind] = s.name;
  }
  return choices;
}

function serviceSetting(s, row) {
  return `<tr data-kind="${esc(s.kind)}" data-name="${esc(s.name)}" data-transport="${s.transport}">
    <td><input type="checkbox" aria-label="Enable ${esc(s.name)}" ${row.enabled?"checked":""}></td>
    <th scope="row">${esc(s.name)}${s.preset?"":btn("remove-check","Remove "+s.name,"close","only quiet")}</th>
    <td>${s.transport}</td>
    <td><input type="number" aria-label="${esc(s.name)} port" min="1" max="65535" required value="${row.port}"></td>
  </tr>`;
}

function serviceOptions(c) {
  const list = db.serviceCatalog.filter(s => c.service_checks[s.kind]);
  const count = list.filter(s => c.service_checks[s.kind].enabled).length;
  return `<section class="panel" id="servicePanel"><h2>Services</h2>
    ${toggle("services","Check known devices","Include service checks in full scans and show Services in the sidebar.")}
    <details ${c.services?"open":""} id="serviceOptions">
      <summary>Services and ports <span id="enabledCount">${count} enabled</span></summary>
      <div class="serviceGrid"><div>
      <div class="serviceTools">
        <input type="search" id="serviceSearch" placeholder="Find a service or port" aria-label="Find a service or port">
        ${btn("add-check","Add service","plus")}
      </div>
      <div class="serviceList">
        <table aria-label="Service checks"><thead><tr><th>On</th><th>Service name</th><th>Type</th><th>Port</th></tr></thead>
        <tbody id="checkRows">${list.map(s=>serviceSetting(s,c.service_checks[s.kind])).join("")}</tbody></table>
        <p id="noChecks" hidden>No matching services</p>
      </div>
      <small>TCP checks show whether a port opens. SNMPv3 requires a matching reply.</small>
      </div><div class="deviceOptions">
      <h3>Selected ports</h3><div id="selectedChecks"></div>
      ${area("service_devices","Additional known device IPs",c.service_devices,3)}
      <small>Web directory devices are included. Add individual IPs within your network scope. Exclusions apply.</small>
      </div></div>
    </details></section>`;
}

function filterChecks() {
  const term = $("#serviceSearch").value.trim().toLowerCase();
  const selected = [];
  let shown = 0;
  for (const row of $("#checkRows").rows) {
    const {name, transport} = row.dataset;
    row.hidden = ![name,transport,row.querySelector("input[type=number]").value]
      .some(v=>v.toLowerCase().includes(term));
    if (!row.hidden) shown++;
    if (row.querySelector("input[type=checkbox]").checked) {
      const port = row.querySelector("input[type=number]").value;
      selected.push(`<span>${esc(name)} <b>${esc(port)}<small>/${transport}</small></b></span>`);
    }
  }
  $("#selectedChecks").innerHTML = selected.join("") || "<small>No services selected</small>";
  $("#enabledCount").textContent = `${selected.length} enabled`;
  $("#noChecks").hidden = !!shown;
}

function readChecks() {
  return Object.fromEntries(Array.from($("#checkRows").rows, row=>[row.dataset.kind, {
    port:row.querySelector("input[type=number]").valueAsNumber,
    enabled:row.querySelector("input[type=checkbox]").checked
  }]));
}

function addCheckDialog() {
  showDialog("Add service", `<form id="newCheck">
    <div class="checkEntry">
      <label>Service name<input name="serviceName" list="serviceSuggestions" maxlength="40" placeholder="IIS or LDAP" required></label>
      <label>Port<input name="servicePort" type="number" min="1" max="65535" placeholder="Default"></label>
    </div>
    <datalist id="serviceSuggestions">${db.serviceCatalog.filter(s=>s.preset).map(s=>opt(s.name,s.name)).join("")}</datalist>
    <p>Verify checks the name and port locally. Custom services use TCP availability checks.</p>
    <output id="checkFeedback" aria-live="polite"></output>
    <div class="row"><button id="verifyCheck" class="primary">Verify</button>${btn("close","Cancel")}</div>
  </form>`);
}

async function verifyCheck(form) {
  const input = form.elements;
  if (form.confirmed) {
    const check = form.confirmed;
    const body = $("#checkRows");
    let row = Array.from(body.rows).find(r=>r.dataset.kind === check.kind);
    if (!row) {
      body.insertAdjacentHTML("afterbegin",serviceSetting(check,{port:check.port,enabled:true}));
      row = body.rows[0];
    }
    row.querySelector("input[type=number]").value = check.port;
    row.querySelector("input[type=checkbox]").checked = true;
    $("#serviceSearch").value = "";
    $("#settings").elements.services.checked = true;
    filterChecks();
    $("#modal").close();
    row.querySelector("input[type=number]").focus();
    notice("Service enabled. Save settings to apply.");
    return;
  }
  const name = input.serviceName.value, raw = input.servicePort.value;
  const check = await api("services/verify",{name,port:raw ? Number(raw) : null});
  if (name !== input.serviceName.value || raw !== input.servicePort.value || !form.isConnected) return;
  const rows = Array.from($("#checkRows").rows);
  const existing = rows.find(r=>r.dataset.kind.toLowerCase() === check.kind.toLowerCase());
  if (existing) {
    check.kind = existing.dataset.kind;
    check.name = existing.dataset.name;
    if (!raw) {
      const input = existing.querySelector("input[type=number]");
      if (input.validity.valid && ![9100,9101,9102].includes(input.valueAsNumber)) check.port = input.valueAsNumber;
    }
  }
  const duplicate = rows.find(r=>r !== existing && r.dataset.transport === check.transport &&
    r.querySelector("input[type=checkbox]").checked && r.querySelector("input[type=number]").valueAsNumber === check.port);
  if (duplicate) throw new Error(`${check.transport} port ${check.port} is already enabled for ${duplicate.dataset.name}.`);
  const method = check.kind === "snmp" ? "SNMPv3 discovery" : "TCP availability";
  $("#checkFeedback").textContent = `${check.name} · ${check.port}/${check.transport} · ${method} supported`;
  $("#verifyCheck").textContent = existing ? "Apply to table" : "Add to table";
  form.confirmed = check;
}

function readSettings(form) {
  const fields = form.elements, changes = {};
  for (const key of Object.keys(db.settings)) {
    const el = fields[key];
    if (el && !el.matches?.(":disabled")) changes[key] = el.type === "checkbox" ? el.checked :
      el.type === "number" ? el.valueAsNumber : el.value;
  }
  if (changes.schedule_mode === "interval") {
    changes.interval = fields.hours.valueAsNumber * 60 + fields.minutes.valueAsNumber;
  }
  changes.service_checks = readChecks();
  return changes;
}

document.addEventListener("change",e=>{
  const el = e.target;
  if (el.name === "schedule_mode") {
    const calendar = el.value === "calendar";
    $("#intervalInputs").hidden = $("#intervalInputs").disabled = calendar;
    $("#calendarInputs").hidden = $("#calendarInputs").disabled = !calendar;
  }
  if (el.closest("#checkRows")) filterChecks();
});

document.addEventListener("input",e=>{
  if (e.target.id === "serviceSearch") filterChecks();
  if (e.target.form?.id === "newCheck") {
    e.target.form.confirmed = null;
    $("#checkFeedback").textContent = $("#modalError").textContent = "";
    $("#verifyCheck").textContent = "Verify";
  }
});

document.addEventListener("invalid",e=>{
  if (e.target.closest("#checkRows")) {
    $("#serviceOptions").open = true;
    $("#serviceSearch").value = "";
    filterChecks();
  }
},true);
