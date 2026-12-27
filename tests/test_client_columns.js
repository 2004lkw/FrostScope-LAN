"use strict";

const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const vm = require("node:vm");

const mac = "02:00:00:00:00:01";
const wireless = {name:"Tablet", kind:"Wireless", live:true, mac,
  wifi:{dbm:-60, bars:4, band:"5 GHz"}};

function dashboard(devices = []) {
  const ip = "192.0.2.1";
  const host = {ip, status:"Responding", web:[], services:[],
    unifi:{devices, dns:[], warnings:[]}};
  const nodes = {"#deviceRows":{}, "#deviceCount":{}};
  const app = vm.createContext({
    hosts:new Map([[ip, host]]), db:{settings:{unifi:true}, deviceFavorites:[]},
    $:id=>nodes[id], document:{addEventListener(){}}, navigator:{},
    esc:x=>String(x??""), date:String, age:String, num:String, pingLabel:()=>"OK",
    icon:()=>"", btn:(op,label)=>`<button data-do="${op}">${label}</button>`,
    notice:text=>{ app.message=text; }
  });
  for (const file of ["unifi.js", "devices.js"]) {
    vm.runInContext(readFileSync("frostscope/static/"+file, "utf8"), app, {filename:file});
  }
  app.fullNetwork = () => {
    app.deviceRows();
    return nodes["#deviceRows"].innerHTML;
  };
  return app;
}

test("both tables pair each MAC with its own signal and band when clients share an IP", () => {
  const other = {...wireless, mac:"02:00:00:00:00:02", wifi:{dbm:-80, bars:1, band:"2.4 GHz"}};
  const app = dashboard([wireless, other]);
  for (const html of [app.fullNetwork(), app.insightRows()]) {
    const headers = [...html.matchAll(/<th\b[^>]*>([^<]+)<\/th>/g)].map(m=>m[1]);
    const start = headers.indexOf("MAC address");
    assert.deepEqual(headers.slice(start,start+3), ["MAC address", "Signal", "Band"]);
    const rows = [...html.matchAll(/<tr>([\s\S]*?)<\/tr>/g)].slice(1).map(m=>m[1]);
    assert.equal(rows.length, 2);
    assert.equal(rows[0].match(/<td\b/g).length, headers.length);
    assert.match(rows[0], /rowspan="2"/);
    assert.equal(rows[1].match(/<td\b/g).length, 4);
    for (const [i, client] of [wireless, other].entries()) {
      const cells = rows[i].split("</td>");
      const index = i ? 1 : start;
      assert.match(cells[index], /data-do="copy-mac"/);
      assert.ok(cells[index].includes(`class="mono macValue">${client.mac}</span>`));
      assert.ok(cells[index+1].includes(`${client.wifi.bars}/5`));
      assert.ok(cells[index+2].includes(client.wifi.band));
    }
  }
});

test("wired and cached addresses stay copyable without old wireless readings", () => {
  for (const client of [{...wireless, kind:"Wired"}, {...wireless, live:false}]) {
    const html = dashboard([client]).fullNetwork();
    assert.match(html, /Copy MAC address 02:00:00:00:00:01/);
    assert.doesNotMatch(html, /5 GHz|dBm|wifiLevel/);
  }
  const missing = dashboard([{...wireless, mac:"", wifi:null}]).fullNetwork();
  assert.doesNotMatch(missing, /copy-mac|wifiLevel/);
  assert.match(missing, /Unavailable/);
});

test("vendors stay next to the correct MAC and are searchable in either table", () => {
  const clients = [{...wireless, vendor:"Locally assigned", prefix:""},
    {...wireless, mac:"b8:27:eb:00:00:02", vendor:"Raspberry Pi Foundation", prefix:"B827EB"}];
  const app = dashboard(clients);
  for (const html of [app.fullNetwork(), app.insightRows()]) {
    const cells = [...html.matchAll(/<td class="clientMac"[^>]*>([\s\S]+?)<\/td>/g)].map(m=>m[1]);
    assert.equal(cells.length, 2);
    assert.match(cells[0], /Locally assigned/);
    assert.doesNotMatch(cells[0], /Raspberry|OUI/);
    assert.match(cells[1], /title="OUI B8:27:EB">Raspberry Pi Foundation/);
  }
  for(const term of ["raspberry","b827eb","unrelated"]) {
    vm.runInContext(`deviceFilter.term=insightsUI.term=${JSON.stringify(term)}`,app);
    assert.equal(app.filteredDevices().length,term==="unrelated"?0:1);
    assert.equal(app.insightSelection().length,term==="unrelated"?0:1);
  }
});

test("a custom device name is independent of website names and history stays read-only", () => {
  const app = dashboard();
  const h=app.hosts.values().next().value;
  delete h.unifi;
  app.db.settings.unifi=false;
  h.status="Unknown";
  h.device_name="Desk";
  assert.match(app.fullNetwork(),/Edit device name for 192.0.2.1 · Desk/);
  h.labels=["Page one","Page two"];
  assert.match(app.fullNetwork(),/Website names">Page one · Page two/);
  vm.runInContext('deviceFilter.term="desk"',app);
  assert.equal(app.filteredDevices().length,1);
  vm.runInContext("snapshot={}",app);
  assert.match(app.fullNetwork(),/>Desk<\/b>/);
  assert.doesNotMatch(app.fullNetwork(),/edit-name/);
});

test("no client leaves placeholders, disabling the add-on removes all four columns", () => {
  const app = dashboard();
  delete app.hosts.values().next().value.unifi;
  assert.match(app.fullNetwork(), /data-label="MAC address">—<\/td>/);
  app.db.settings.unifi=false;
  assert.doesNotMatch(app.fullNetwork(), /UniFi device|MAC address|Signal|Band|clientTable/);
});

test("compact rows use the matching field labels with either add-on disabled", () => {
  const app = dashboard([wireless]);
  for (const services of [true,false]) {
    for (const unifi of [true,false]) {
      Object.assign(app.db.settings, {services,unifi});
      const html = app.fullNetwork();
      const labels = [...html.matchAll(/data-field="([^"]+)"/g)].map(m=>m[1]);
      assert.deepEqual(labels, ["IP address","Custom name","DNS names","Status","Ping","Websites",
        ...(services?["Services"]:[]),"Last seen"]);
      assert.equal(html.includes("withServices"), services);
      assert.equal(html.includes("copy-mac"), unifi);
    }
  }
});

const value = {textContent:mac};
const button = {parentElement:{querySelector:selector=>selector===".macValue"?value:null}};

test("copy button writes only the MAC", async () => {
  const app = dashboard();
  const writes = [];
  app.navigator.clipboard = {writeText:async text=>writes.push(text)};
  await app.copyMac(button);
  assert.deepEqual(writes, [mac]);
  assert.equal(app.message, "Copied "+mac);
});

test("HTTP fallback copies the address or leaves it selected for manual copy", async () => {
  for (const allowed of [true, false]) {
    const app = dashboard();
    if (!allowed) app.navigator.clipboard = {writeText:async ()=>{throw Error("Denied");}};
    let selected, command, contents;
    app.window = {getSelection:()=>({
      removeAllRanges(){ selected=null; }, addRange(range){ selected=range.node; }
    })};
    app.document.createRange = ()=>({selectNodeContents(node){ this.node=node; }});
    app.document.execCommand = op=>{ command=op; contents=selected.textContent; return allowed; };
    await app.copyMac(button);
    assert.equal(command, "copy");
    assert.equal(contents, mac);
    assert.equal(selected, allowed?null:value);
    assert.match(app.message, allowed?/^Copied /:/^MAC address selected/);
  }
});
