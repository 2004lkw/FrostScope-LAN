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
    "main":main, "#modal":{addEventListener(){}},
    '#bar [data-do="sidebar"]':toggle, '#bar [data-do="menu"]':drawer,
    '#page [data-do="devices-focus"]':focus
  };
  const mobile = {matches:false, addEventListener(name,f){this.change=f;}};
  const screen = {matches:compact, addEventListener(name,f){this.change=f;}};
  const app = vm.createContext({
    document:{
      body:{classList:{contains:k=>classes.has(k),toggle:(k,on)=>on?classes.add(k):classes.delete(k)}},
      querySelector:selector=>elements[selector], addEventListener(name,f){ events[name]=f; }
    },
    window:{matchMedia:q=>q.includes("1010px")?mobile:screen,addEventListener(){},scrollTo(){}},
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    fetch:()=>new Promise(()=>{}), setInterval(){}
  });
  for (const file of ["devices.js","app.js"]) {
    vm.runInContext(readFileSync("frostscope/static/"+file,"utf8"), app, {filename:file});
  }
  app.updateSidebarLayout();
  return {app, classes, toggle, drawer, mobile, screen, main, focus, events, elements};
}

test("wide sidebar preference survives a reload and overrides the screen default", () => {
  const saved = new Map();
  const desktop = dashboard(saved);
  assert.equal(desktop.toggle["aria-expanded"],"true");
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
  assert.match(focus.outerHTML,/Exit focus/);
  assert.match(app.networkActions(),/Exit focus/);
  const escape = () => events.keydown({key:"Escape",preventDefault(){}});
  elements["#modal"].open=true;
  escape();
  assert.ok(classes.has("networkFocus"));
  elements["#modal"].open=false;
  escape();
  assert.ok(!classes.has("networkFocus"));
  assert.match(focus.outerHTML,/Focus view/);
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
