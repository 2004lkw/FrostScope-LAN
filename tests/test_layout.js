"use strict";

const assert = require("node:assert/strict");
const {test} = require("node:test");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");

function dashboard(storage = new Map(), compact = false) {
  const classes = new Set(), events = {};
  const control = () => ({setAttribute(k,v){ this[k]=v; }, focus(){}});
  const toggle = control(), drawer = control(), focus = control(), main = {};
  const elements = {
    "main":main, "#modal":{addEventListener(){}}, "#tip":{hidden:true},
    '#bar [data-do="sidebar"]':toggle, '#bar [data-do="menu"]':drawer,
    '#page [data-do="devices-focus"]':focus
  };
  const mobile = {matches:false, addEventListener(name,f){this.change=f;}};
  const screen = {matches:compact, addEventListener(name,f){this.change=f;}};
  const app = vm.createContext({
    CSS:{escape:String},
    document:{
      activeElement:{},
      body:{classList:{contains:k=>classes.has(k),toggle:(k,on)=>on?classes.add(k):classes.delete(k)}},
      querySelector:selector=>elements[selector], addEventListener(name,f){ events[name]=f; }
    },
    window:{matchMedia:q=>q.includes("1010px")?mobile:screen,addEventListener(){},scrollTo(){}},
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    fetch:()=>new Promise(()=>{}), setInterval(f){app.tick=f;}
  });
  for (const file of ["network.js","devices.js","library.js","tri-action.js","app.js"]) {
    vm.runInContext(readFileSync("frostscope/static/"+file,"utf8"), app, {filename:file});
  }
  app.updateSidebarLayout();
  return {app, classes, toggle, drawer, mobile, screen, main, focus, events, elements};
}

test("a newly installed version offers one refresh without discarding work in the open tab",()=>{
  const {app,elements}=dashboard();
  const button={};
  const banner=elements["#clientUpdate"]={querySelector:()=>button};
  app.checkClientVersion("0.12.1");
  assert.equal(banner.hidden,true);
  app.checkClientVersion("0.12.2");
  assert.equal(banner.hidden,false);
  assert.match(button.textContent,/Refresh.*0\.12\.2/);
  app.checkClientVersion("0.12.2");
  assert.equal(banner.hidden,false);
  app.checkClientVersion("0.12.1");
  assert.equal(banner.hidden,true);
});

test("wide sidebar preference survives a reload and overrides the screen default", () => {
  const saved = new Map();
  const desktop = dashboard(saved);
  assert.equal(desktop.toggle["aria-expanded"],"true");
  assert.match(desktop.toggle.innerHTML,/^<svg/);
  assert.doesNotMatch(desktop.toggle.innerHTML,/<span|sidebar/);
  desktop.app.toggleSidebar();
  const next = dashboard(saved);
  assert.equal(next.toggle["aria-label"],"Show sidebar");
  assert.equal(next.toggle["aria-expanded"],"false");
  next.app.toggleSidebar();
  assert.equal(dashboard(saved,true).toggle["aria-label"],"Hide sidebar");
  assert.equal(dashboard(new Map(),true).toggle["aria-label"],"Show sidebar");
});

test("rotation keeps the drawer usable and restores the wide layout", () => {
  const {app, classes, mobile, main, drawer} = dashboard();
  app.toggleSidebar();
  mobile.matches=true;
  mobile.change();
  assert.ok(!classes.has("sidebarHidden"));
  app.setMenu(true);
  assert.equal(drawer["aria-expanded"],"true");
  assert.equal(main.inert,true);
  mobile.matches=false;
  mobile.change();
  assert.equal(main.inert,false);
  assert.equal(drawer["aria-expanded"],"false");
  assert.ok(classes.has("sidebarHidden"));
});

test("focus is temporary, preserves the sidebar choice and lets dialogs handle Escape first", async () => {
  const saved = new Map();
  const {app, classes, events, elements, focus} = dashboard(saved);
  app.toggleSidebar();
  await app.deviceAction("devices-focus");
  assert.match(focus.outerHTML,/aria-label="Exit focus"/);
  assert.doesNotMatch(focus.outerHTML,/<span/);
  assert.match(app.networkActions(),/Exit focus/);
  const escape = () => events.keydown({key:"Escape",preventDefault(){}});
  elements["#modal"].open=true;
  escape();
  assert.ok(classes.has("networkFocus"));
  elements["#modal"].open=false;
  escape();
  assert.ok(!classes.has("networkFocus"));
  assert.match(focus.outerHTML,/aria-label="Focus view"/);
  assert.doesNotMatch(focus.outerHTML,/<span/);
  assert.deepEqual([...saved.values()],["hidden"]);
});

test("a browser that blocks storage still lets the user toggle the sidebar", () => {
  const denied = ()=>{throw Error("Storage blocked");};
  const {app, toggle} = dashboard({get:denied,set:denied});
  app.toggleSidebar();
  assert.equal(toggle["aria-expanded"],"false");
  app.toggleSidebar();
  assert.equal(toggle["aria-expanded"],"true");
});

test("live results follow the first surviving row and retain horizontal scroll", () => {
  const {app,elements}=dashboard();
  const win=app.window;
  const moves=[];
  Object.assign(win,{scrollX:0,scrollY:600,innerHeight:800,scrollTo(x,y){moves.push(y);win.scrollY=y;}});
  let table={scrollLeft:74,scrollTop:0};
  const row=(anchor,y)=>({dataset:{anchor},getBoundingClientRect:()=>({top:y-win.scrollY,bottom:y+80-win.scrollY})});
  let rows=[row("offscreen",430),row("first",570),row("second",650),row("later",1500)];
  elements["#page"]={
    querySelectorAll:s=>s===".tablebox"?[table]:rows,
    querySelector:s=>rows.find(r=>s===`[data-anchor="${r.dataset.anchor}"]`)
  };
  const restore=app.rememberPosition();
  // The first row disappeared, and a new row was added above the second.
  rows=[row("new",660),row("second",740)];
  table={scrollLeft:0,scrollTop:0};
  win.scrollY=0;
  restore();
  assert.deepEqual(moves,[690]);
  assert.equal(table.scrollLeft,74);
  // Browsers with native scroll anchoring must not be adjusted a second time.
  const anchored=app.rememberPosition();
  rows=[row("new",600),row("second",680)];
  win.scrollY-=60;
  anchored();
  assert.deepEqual(moves,[690]);
  const lost=app.rememberPosition();
  rows=[];win.scrollY=0;
  lost();
  assert.deepEqual(moves,[690,630]);
  win.scrollY=0;
  app.rememberPosition()();
  assert.deepEqual(moves,[690,630]);
});

test("a final result during a swipe waits for momentum and is drawn once before the next poll",async()=>{
  const {app,events}=dashboard();
  let now=10000;
  app.Date={now:()=>now};
  const draws=[];
  app.refresh=async()=>vm.runInContext("db={...db,active:null}",app);
  app.sidebar=()=>{};
  app.render=(keep,live)=>{draws.push([keep,live]);vm.runInContext("deferredPage=false",app);};
  vm.runInContext('page="network";db={settings:{},active:1,runs:[],deviceFavorites:[]}',app);
  events.touchstart({touches:[{}]});
  await app.tick();
  now+=1000;
  await app.tick();
  events.touchend({touches:[]});
  now+=900;
  events.scroll();
  now+=100;
  await app.tick();
  assert.deepEqual(draws,[]);
  now+=1000;
  await app.tick();
  now+=1000;
  await app.tick();
  assert.deepEqual(draws,[[true,true]]);
});

test("an open name editor defers live updates and Escape cancels without leaving focus view",async()=>{
  const {app,classes,events,elements}=dashboard();
  await app.deviceAction("devices-focus");
  const button={hidden:true,focus(){this.focused=true;}};
  const form={previousElementSibling:button,remove(){delete elements["#page .nameEditor"];}};
  elements["#page .nameEditor"]=form;
  let draws=0;
  app.render=async()=>{draws++;};
  vm.runInContext('page="devices";deferredPage=true',app);
  await app.drawLiveResults();
  assert.equal(draws,0);
  events.keydown({key:"Escape",target:{closest:()=>form},preventDefault(){}});
  assert.ok(classes.has("networkFocus"));
  assert.ok(button.focused&&!button.hidden);
  await app.drawLiveResults();
  assert.equal(draws,1);
});

test("website details return to the original subnet, scroll position and focus view",async()=>{
  const {app,classes,elements}=dashboard();
  app.location={hash:"#site/7"};
  const root=elements["#page"]={querySelectorAll:()=>[],querySelector:()=>null};
  app.window.scrollY=460;
  app.window.scrollTo=(_,y)=>{app.window.scrollY=y};
  app.sidebar=app.hidePreview=app.loadDetailPicture=()=>{};
  app.api=async path=>path==="network"?[{ip:"192.0.2.7",web:[],services:[]}]:{events:[],recent:[]};
  app.networkView=()=>"map";
  const cell=elements['.addressCell[data-id="192.0.2.7"]']={focus(){this.focused=true}};
  classes.add("networkFocus");
  vm.runInContext('db={settings:{},sites:[{id:7,ip:"192.0.2.7",port:80,title:"Example"}]};page="network";mapSubnet="192.0.2";mapLayers.web=false',app);
  await app.render();
  assert.match(root.innerHTML,/class="back" href="#network".*Network map/);
  assert.doesNotMatch(root.innerHTML,/Directory/);
  assert.equal(app.window.scrollY,0);
  assert.ok(!classes.has("networkFocus"));
  await app.render(true);
  app.location.hash="#network";
  await app.render();
  assert.equal(root.innerHTML,"map");
  assert.equal(app.window.scrollY,460);
  assert.equal(vm.runInContext("mapSubnet",app),"192.0.2");
  assert.equal(vm.runInContext("mapLayers.web",app),false);
  assert.ok(classes.has("networkFocus")&&cell.focused);
  assert.match(app.detailBack(),/href="#sites".*Websites/);
  for(const [page,label] of [["devices","Full network"],["activity","Activity"],["runs","Scan history"],["history","All-time seen"]]){
    app.location.hash="#site/7";
    vm.runInContext("page="+JSON.stringify(page),app);
    await app.render();
    assert.ok(app.detailBack().includes('href="#'+page+'"')&&app.detailBack().includes(label));
  }
});

test("Websites and optional Services appear under Full network with focused lists",async()=>{
  const {app,elements}=dashboard();
  const rail=elements["#sidebar"]={dataset:{},querySelectorAll:()=>[]};
  for(const selector of ["#bar .schedule","#bar .schedule i","#bar .schedule span","#scanControl","#websiteCount"]){
    elements[selector]={dataset:{},classList:{toggle(){}}};
  }
  vm.runInContext('db={ready:true,settings:{services:true},sites:[],version:"1"};page="sites"',app);
  app.sidebar();
  assert.match(rail.innerHTML,/href="#devices".*networkChildren[^>]*>\s*<a href="#sites".*<a href="#services"/);
  assert.match(rail.innerHTML,/href="#tri-action".*Tips &amp; Notes<\/a>/);
  assert.doesNotMatch(rail.innerHTML,/Ports on known devices/);
  const sites=app.directoryView(false);
  assert.match(sites,/data-do="export"/);
  assert.doesNotMatch(sites,/combined web directory|<h2>Results|Targeted scan/);
  app.serviceChoices=()=>({all:"All services"});
  app.URLSearchParams=URLSearchParams;
  app.api=async()=>({counts:{all:1,reachable:1},items:[{ip:"192.0.2.7",port:80,protocol:"Example",state:"open"}]});
  const services=await app.servicesView();
  assert.match(services,/data-do="export-services"/);
  assert.match(services,/TCP open/);
  assert.doesNotMatch(services,/<h2>Availability|<h2>Results|Websites|<th>First seen/);
  vm.runInContext("db.settings.services=false",app);
  app.sidebar();
  assert.doesNotMatch(rail.innerHTML,/href="#services"/);
});

test("website previews use browser captures and refresh without file controls",async()=>{
  const {app,elements}=dashboard();
  vm.runInContext(readFileSync("frostscope/static/previews.js","utf8"),app);
  const settings={previews:true,screenshot_mode:"scan",screenshot_hours:24};
  const site={id:7,title:"Sample",state:"online"};
  const photo={captured:1750000000,allowed:true,eligible:true,browser:true};
  app.fixture={sites:[site],settings,browser:true,savedScreenshots:12};
  vm.runInContext("db=fixture",app);
  const saved=app.picture(site,photo);
  const first=app.picture(site,{...photo,captured:null});
  const unavailable=app.picture(site,{allowed:true,browser:false});
  assert.match(saved,/Refresh screenshot/);
  assert.match(saved,/Captured · /);
  assert.match(app.previewSettings(settings),/Automatic during scans/);
  assert.match(app.previewSettings(settings),/12 screenshots saved/);
  assert.doesNotMatch(app.previewSettings(settings),/Update service|first view/);
  assert.match(first,/Capture screenshot/);
  const failed={...photo,captured:null,error:"A script <redirected>"};
  assert.match(app.picture(site,failed),/A script &lt;redirected&gt;/);
  assert.doesNotMatch(app.picture(site,failed,true),/redirected/);
  assert.match(app.picture(site,{...photo,error:failed.error}),/Last successful capture/);
  assert.match(app.picture(site,{...photo,error:failed.error}),/A script &lt;redirected&gt;/);
  assert.match(app.picture({...site,code:404},{...failed,error:"HTTP 404 returned an empty page."},true),/404 · Empty response/);
  const pending=app.picture(site,{...photo,captured:null,busy:true,error:"Try again shortly."},true);
  const refreshing=app.picture(site,{...photo,busy:true,error:"Try again shortly."},true);
  assert.match(unavailable,/current or next scan completes/);
  assert.match(pending,/current or next scan completes/);
  assert.match(refreshing,/<img /);
  assert.doesNotMatch(pending+unavailable+refreshing,/try again|service unavailable|rendering|refreshing|wait/i);
  assert.doesNotMatch(saved+first+unavailable+app.previewSettings(settings),/upload|type="file"|save screenshot|replace screenshot/i);
  const calls=[];
  const box=elements["#detailPicture"]={isConnected:true,dataset:{id:"7"}};
  app.api=async(path,data)=>{calls.push({path,force:data?.force});if(!data?.force)assert.equal(data,undefined);return photo;};
  await app.loadPicture(site,{isConnected:true,dataset:{},id:"hoverPicture"},undefined,()=>true);
  app.loadDetailPicture();
  await app.shotAction("shot-refresh","7");
  assert.deepEqual(calls,[
    {path:"sites/7/preview",force:undefined},
    {path:"sites/7/preview",force:undefined},
    {path:"sites/7/preview",force:true}
  ]);
  assert.match(box.innerHTML,/Refresh screenshot/);
});

test("updating a subnet keeps the same button, keyboard tab stop and address hint",()=>{
  const {app,elements}=dashboard();
  const net="192.0.2", ip=net+".8";
  const host={ip,status:"Responding",ping:"reply",latency:7,web:[],services:[]};
  app.host=host;
  app.insightText=()=>"";
  vm.runInContext('db={settings:{ping:true}};hosts.set(host.ip,host);networkNets=["192.0.2"]',app);
  const cells=Array.from({length:256},()=>({dataset:{}}));
  const cell=cells[8]={dataset:{id:ip},className:"addressCell silent",title:"old",tabIndex:0,
    setAttribute(k,v){this[k]=v;}};
  const hint={dataset:{ip}},count={},gap={};
  const nodes={".addressGrid":{children:cells},".addressHint":hint,".section small":count,".quietRange":gap};
  app.document.querySelectorAll=()=>[{dataset:{anchor:net},querySelector:k=>nodes[k]}];
  app.document.createElement=()=>({content:{}});
  elements["#mapSubnet"]={value:"all"};
  elements["#mapStatus"]={innerHTML:"Scanning…"};
  elements[".mapToolbar"]={isEqualNode:()=>true};
  assert.equal(app.refreshNetworkMap(),true);
  assert.equal(cells[8],cell);
  assert.equal(cell.tabIndex,0);
  assert.equal(cell.className,"addressCell lit ping");
  assert.equal(cell["aria-label"],"192.0.2.8 · Ping 7 ms");
  assert.equal(hint.textContent,cell.title);
  assert.equal(count.textContent,"1 of 1 responding");
  assert.equal(elements["#mapStatus"].innerHTML,"");
  host.ping="silent";host.status="No response";
  assert.equal(app.refreshNetworkMap(),true);
  assert.equal(cell.className,"addressCell silent");
  assert.equal(count.textContent,"0 of 1 responding");
  assert.match(gap.innerHTML,/\.8/);
  vm.runInContext("hosts.clear()",app);
  assert.equal(app.refreshNetworkMap(),false);
});

test("large networks render one level at a time and gaps cross real page boundaries",()=>{
  const {app}=dashboard();
  app.insightText=()=>"";
  vm.runInContext('db={settings:{map_networks:"172.20.0.0/16"}};networkNets=["172.20.0.0/16"]',app);
  const rows=["172.20.99.254","172.20.99.255","172.20.100.0","172.20.100.1","172.20.100.3",
    "172.20.255.255"].map((ip,i)=>({ip,status:i===5?"Responding":"No response",web:[],services:[],
      ping:i===5?"reply":"silent"}));
  app.rows=rows;
  vm.runInContext("hosts=new Map(rows.map(h=>[h.ip,h]))",app);
  const data=app.subnetData("172.20.0.0/16");
  assert.equal(data.addresses.length,256);
  assert.equal(data.addresses[0].emptyBlock,true);
  assert.equal(data.addresses[99].status,"Unknown");
  assert.match(data.gap,/172.20.99.254–172.20.100.1 · 4 addresses/);
  assert.equal(data.addresses[255].ip,"172.20.255.0/24");
  assert.equal(data.addresses[255].status,"Responding");
  const grid=app.networkCards();
  assert.equal(grid.match(/class="addressCell /g).length,256);
  assert.match(grid,/65,536 addresses/);
  assert.match(grid,/network-zoom" data-id="172.20.255.0\/24"/);
  assert.equal(app.subnetData("172.20.255.0/24").addresses[255],rows[5]);
  assert.match(app.subnetCard("172.20.255.0/24"),/network-host" data-id="172.20.255.255"/);
  assert.equal(app.subnetPath("172.20.255.0/24").join(),"172.20.0.0/16");
});

test("all IPv4 prefix lengths fit in 256 squares, including tiny and nested networks",()=>{
  const {app}=dashboard();
  vm.runInContext('db={settings:{}}',app);
  for(let prefix=0;prefix<=32;prefix++){
    const {addresses,range,step}=app.subnetData("0.0.0.0/"+prefix);
    assert.equal(addresses.length*step,range.size);
    assert.ok(addresses.length<=256);
    if(prefix<24)assert.equal(app.bounds(addresses.at(-1).ip).end,range.end);
  }
  assert.equal(app.within("0.0.0.0/0","255.255.255.255"),true);
  assert.equal(app.within("192.0.2.128/25","192.0.2.127"),false);
  assert.equal(app.within("192.0.2.128/25","192.0.2.255"),true);
  assert.equal(app.subnetPath("172.24.16.0/24",["172.16.0.0/12"]).join(),"172.16.0.0/12,172.24.0.0/16");
  const rows=[{ip:"192.0.2.7"},{ip:"192.0.2.128"},{ip:"192.0.3.1"}];
  assert.equal(app.networkGroups(rows,["192.0.2.128/25"]).join(),"192.0.2.0/25,192.0.2.128/25,192.0.3");
  assert.equal(app.networkGroups(rows,["192.0.2.0/23"]).join(),"192.0.2.0/23");
  vm.runInContext('networkNets=["192.0.2.0/23","192.0.2.128/25"]',app);
  assert.equal(app.mapPages().join(),"192.0.2.0/23");
  assert.match(app.subnetOptions("all"),/192.0.2.128\/25/);
  assert.equal(app.subnetPath("192.0.2.128/25").join(),"192.0.2.0/23,192.0.2.0/24");
  assert.equal(app.subnetPath("192.0.2.254/31").join(),"192.0.2.128/25");
});

test("a large imported list is cached while current results keep their status and labels",async()=>{
  const {app}=dashboard();
  let requests=0;
  app.api=async path=>{
    if(path==="network/imports"){
      requests++;
      return {"192.0.2.253":"Lab","192.0.2.1":"Router","192.0.2.12":"Desk"};
    }
    assert.equal(path,"network?compact=1");
    return [{ip:"192.0.2.12",device_name:"Library",status:"Responding",web:[],services:[],ping:"reply"}];
  };
  vm.runInContext('db={importedDevices:3,nameRevision:1,settings:{map_networks:"192.0.2.0/24"}}',app);
  const rows=await app.liveHosts();
  assert.equal(rows.map(h=>h.ip).join(),"192.0.2.1,192.0.2.12,192.0.2.253");
  assert.equal(rows[0].status,"Unknown");
  assert.equal(rows[1].status,"Responding");
  assert.equal(rows[1].device_name,"Library");
  assert.equal(rows[1].imported_name,"Desk");
  await app.liveHosts();
  assert.equal(requests,1);
  vm.runInContext("db.nameRevision++",app);
  await app.liveHosts();
  assert.equal(requests,2);
});

test("Tips & Notes keeps its existing route and uses the same label on return from details",async()=>{
  const {app}=dashboard();
  vm.runInContext('db={settings:{}};page="tri-action";siteReturn={page}',app);
  app.api=async path=>{assert.equal(path,"tri-action");return []};
  const html=await app.triView();
  assert.match(html,/<h1>Tips &amp; Notes<\/h1>/);
  assert.match(html,/aria-label="Search tips and notes"/);
  assert.match(app.detailBack(),/href="#tri-action".*Tips &amp; Notes<\/a>/);
  assert.doesNotMatch(html,/Tri-Action/);
});

test("Tri-Action renders plain text and keeps reviewed tips separate from private notes",()=>{
  const {app}=dashboard();
  const note={category:"Issue",priority:"High",content:"<img onerror=alert(1)>",title:"Monitor",steps:"A & B",link:"https://example.org"};
  const tip={category:"Info",priority:"Low",title:"Review",evidence:"A saved result",reviewed:true};
  const row={key:"web-123",source:"web",subject:"https://example.org/",site:1,note,tip};
  assert.equal(app.triMatches([row],{tab:"tips",term:""}).length,0);
  assert.equal(app.triMatches([row],{tab:"reviewed",term:"saved"}).length,1);
  assert.equal(app.triMatches([row],{tab:"notes",term:"MONITOR",category:"Issue"}).length,1);
  assert.equal(app.triMatches([row],{tab:"notes",term:"",source:"dns"}).length,0);
  const html=app.triCard(row,"notes");
  assert.doesNotMatch(html,/<img|Agent Actions/);
  assert.match(html,/&lt;img/);
  assert.match(html,/target="_blank" rel="noopener noreferrer"/);
  assert.doesNotMatch(app.triCard(row,"reviewed"),/onerror/);
  assert.match(app.triCard({...row,archived:true,site:null},"notes"),/Previous record/);
  assert.match(app.triEditor(row),/name="content"/);
});

test("each matched rule has its own review and a single shared private note",()=>{
  const {app}=dashboard();
  const tip={category:"Issue",priority:"High",title:"Busy",condition:"Recorded a server error.",steps:"Check the queue.",id:"http.503",reviewed:false};
  const row={subject:"https://example.org/private",source:"web",name:"Internal",key:"web-key",note:{content:"secret"},
    tips:[tip,{...tip,id:"wire.clock-skew",reviewed:true},{...tip,id:"wire.empty-html"}]};
  assert.equal(app.triMatches([row],{tab:"notes",term:""}).length,1);
  assert.equal(app.triMatches([row],{tab:"tips",term:""}).length,2);
  assert.equal(app.triMatches([row],{tab:"reviewed",term:""})[0].tip.id,"wire.clock-skew");
  const only=app.triMatches([row],{tab:"tips",term:"",rule:"http.503"});
  assert.equal(only.length,1);
  assert.match(app.triCard(only[0],"tips"),/web-key:http.503/);
  assert.doesNotMatch(app.recommendationBrief(row,tip),/private|secret|Internal/);
  assert.match(app.recommendationBrief(row,tip,true),/example.org\/private/);
  assert.doesNotMatch(app.recommendationBrief({...row,source:"dns"},{...tip,evidence:"Internal resolver"}),/Internal/);
});

test("library distinguishes waiting, off, clear and reviewed rules and exports only filtered definitions",()=>{
  const {app}=dashboard(),lib=app.libraryDefaults();
  const base={title:'Check "alias"',family:"DNS",condition:"Example",steps:"Compare records",priority:"Medium",
    category:"Issue",enabled:true,default:true,checked:2,open:0,reviewed:0,note:"Private",subject:"example.org"};
  lib.rules=[{...base,id:"a"},{...base,id:"b",checked:0},{...base,id:"c",enabled:false,checked:0},
    {...base,id:"d",reviewed:1},{...base,id:"e",open:2}];
  for(const [state,ids] of Object.entries({off:"c",waiting:"b",clear:"a",open:"e",matched:"de",reviewed:"d",changed:"c"})){
    assert.equal(app.libraryMatches({...lib,state}).map(r=>r.id).join(""),ids);
  }
  const found=app.libraryMatches({...lib,state:"reviewed",term:"alias compare"});
  const csv=app.libraryCsv(found);
  assert.equal(csv.trim().split("\r\n").length,2);
  assert.match(csv,/Check ""alias""/);
  assert.doesNotMatch(csv,/Private|example.org/);
  const html=app.libraryRow(found[0],true);
  assert.match(html,/role="switch"/);
  assert.match(html,/aria-checked="true"/);
  assert.match(html,/Compare records/);
});

test("one update action for FrostScope with warnings only for actual runtime problems",()=>{
  const {app}=dashboard();
  const browser={connected:true,image:"0.10.0",version:"0.11.2",required:"0.10.0",managed:true};
  const u={current:"0.11.2",latest:"0.11.2",enabled:true,base:"0.9.0",browser};
  const ok=app.updatePanel(u);
  assert.doesNotMatch(ok,/Screenshot|Chromium|Updates with dashboard/i);
  const upgrading=app.updatePanel({...u,available:true,compatible:true});
  assert.equal(upgrading.match(/data-do="update-install"/g).length,1);
  assert.doesNotMatch(upgrading,/Screenshot|Chromium/i);
  browser.issue="runtime";
  const stale=app.updatePanel(u);
  assert.match(stale,/browser-0.10.0/);
  assert.match(stale,/Installation guide/);
  assert.doesNotMatch(stale,/Updates with dashboard|You’re up to date/);
  browser.issue="signature";
  assert.match(app.updatePanel(u),/failed verification/);
  browser.connected=false;
  assert.doesNotMatch(app.updatePanel(u),/Screenshot service|failed verification|Update in Portainer/);
});
