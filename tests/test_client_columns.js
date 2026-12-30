"use strict";

const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const vm = require("node:vm");

const mac = "02:00:00:00:00:01";
const wireless = {name:"Tablet", kind:"Wireless", live:true, mac,
  wifi:{dbm:-60, bars:4, band:"5 GHz"}};

function dashboard(devices = [], storage=new Map()) {
  const ip = "192.0.2.1";
  const host = {ip, status:"Responding", web:[], services:[],
    unifi:{devices, dns:[], warnings:[]}};
  const nodes = {"#deviceRows":{}, "#deviceCount":{}};
  const app = vm.createContext({
    hosts:new Map([[ip, host]]), db:{settings:{unifi:true}, deviceFavorites:[]},
    $:id=>nodes[id], document:{addEventListener(){}}, navigator:{},
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    sortIp:ip=>ip.split(".").reduce((n,x)=>n*256+Number(x),0),
    opt:(key,label,value)=>'<option value="'+key+'" '+(key===value?"selected":"")+'>'+label+'</option>',
    find:id=>({id,port:80}),endpoint:(s,text)=>text,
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
    const headers = [...html.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/g)].map(m=>m[1].replace(/<[^>]*>/g,"").trim());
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

test("Full Network orders all matches before pagination and remembers the sort in this browser",async()=>{
  const saved=new Map(), app=dashboard([],saved);
  app.hosts.clear();
  for(let i=120;i>=1;--i){
    const ip="192.0.2."+i;
    app.hosts.set(ip,{ip,status:"Responding",web:[],services:[],device_name:"Rack "+i,last_seen:i});
  }
  const ips=()=>[...app.fullNetwork().matchAll(/data-anchor="192\.0\.2\.(\d+)"/g)].map(m=>Number(m[1]));
  assert.deepEqual(ips().slice(0,3),[1,2,3]);
  assert.equal(ips().length,100);
  await app.deviceAction("devices-sort","ip");
  assert.deepEqual(ips().slice(0,3),[120,119,118]);
  app.changeDeviceSort("name");
  assert.deepEqual(ips().slice(0,3),[1,2,3]);
  app.changeDeviceSort("last");
  assert.deepEqual(ips().slice(0,3),[120,119,118]);
  assert.match(app.fullNetwork(),/aria-sort="descending"><button[^>]*data-id="last"/);
  assert.equal((app.fullNetwork().match(/aria-sort=/g)||[]).length,1);
  await app.deviceAction("devices-more");
  assert.equal(ips().length,120);
  assert.deepEqual(ips().slice(-3),[3,2,1]);
  vm.runInContext('deviceFilter.term="Rack 10"',app);
  assert.equal(app.filteredDevices().map(h=>h.last_seen).join(), "109,108,107,106,105,104,103,102,101,100,10");
  assert.match(dashboard([],saved).fullNetwork(),/aria-sort="descending"><button[^>]*data-id="last"/);
  await app.deviceAction("devices-reverse","last");
  assert.equal(ips()[0],10);
  assert.equal(app.hosts.values().next().value.ip,"192.0.2.120");
});

test("network columns use displayed names, numeric measurements and stable missing values",()=>{
  const app=dashboard();
  Object.assign(app.db.settings,{services:true,ping:true});
  vm.runInContext('deviceFilter.status="all"',app);
  app.hosts.clear();
  for(const [n,extra] of [
    [10,{device_name:"rack 2",dns_aliases:["box10"],latency:0,ping:"reply",web:[{port:8000}],
      services:[{name:"SSH",port:2222}],last_seen:500}],
    [2,{imported_name:"Rack 10",hostname:"Box2",latency:15,ping:"reply",web:[{port:443}],
      services:[{name:"SSH",port:22}],last_seen:500}],
    [3,{labels:["Rack 3"],ping:"reply",latency:2,web:[{port:80}],services:[{name:"LDAP",port:389}],last_seen:25}],
    [1,{status:"No response",ping:"silent",latency:88}]
  ]){
    const ip="192.0.2."+n;
    app.hosts.set(ip,{ip,status:"Responding",web:[],services:[],...extra});
  }
  const order=()=>app.filteredDevices().map(h=>h.ip.split(".").pop()).join();
  for(const [key,forward,reverse] of [
    ["name","10,3,2,1","2,3,10,1"],["dns","2,10,1,3","10,2,1,3"],
    ["status","1,2,3,10","2,3,10,1"],["ping","10,3,2,1","2,3,10,1"],
    ["web","3,2,10,1","10,2,3,1"],["services","3,2,10,1","10,2,3,1"],
    ["last","2,10,3,1","3,2,10,1"]
  ]){
    app.changeDeviceSort(key);
    assert.equal(order(),forward,key);
    app.changeDeviceSort(key);
    assert.equal(order(),reverse,key);
  }
  app.changeDeviceSort("services");
  vm.runInContext("snapshot={services:false,ping:true}",app);
  assert.equal(order(),"1,2,3,10");
  assert.doesNotMatch(app.fullNetwork(),/data-id="services"|value="services"/);
  assert.match(app.fullNetwork(),/aria-sort="ascending"><button[^>]*data-id="ip"/);
});

test("UniFi sorting uses visible client readings, keeps shared IPs intact and ignores stale signals",()=>{
  const app=dashboard([{...wireless,kind:"Wired",mac:"02:00:00:00:00:03"},wireless]);
  const add=(last,record)=>{
    const ip="192.0.2."+last;
    app.hosts.set(ip,{ip,status:"Responding",web:[],services:[],unifi:{devices:[record],dns:[],warnings:[]}});
  };
  add(2,{...wireless,name:"Desk",mac:"02:00:00:00:00:02",wifi:{dbm:-66,bars:4,band:"2.4 GHz"}});
  add(3,{...wireless,name:"Cached",live:false,mac:"",wifi:{dbm:-30,bars:5,band:"6 GHz"}});
  for(const [key,expected] of [["client","321"],["mac","213"],["band","213"],["signal","123"],["signal","213"]]){
    app.changeDeviceSort(key);
    assert.equal(app.filteredDevices().map(h=>h.ip.at(-1)).join(""),expected,key);
    assert.match(app.fullNetwork(),/rowspan="2"/);
  }
  app.db.settings.unifi=false;
  assert.doesNotMatch(app.fullNetwork(),/UniFi device|MAC address|Signal|Band/);
  assert.match(app.fullNetwork(),/aria-sort="ascending"><button[^>]*data-id="ip"/);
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
