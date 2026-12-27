"use strict";
const assert=require("node:assert/strict");
const {test}=require("node:test");
const {EventEmitter}=require("node:events");
const {generateKeyPairSync,sign}=require("node:crypto");
const {selectCapture,createSelector}=require("../browser/release.js");
const image=require("../browser/package.json").version;
const {privateKey,publicKey}=generateKeyPairSync("ed25519");
const pick=createSelector(publicKey);
const context="FrostScope screenshot release v1\n";

test("late page requests never write after the final screenshot or an error",async t=>{
  const {capture}=await import("../browser/capture.mjs");
  let clock=100000;
  t.mock.method(Date,"now",()=>clock);
  for(const outcome of ["image","empty","render","disconnect"]){
    const url="http://192.0.2.1/", pending=new Map(), client=new EventEmitter();
    const session=new EventEmitter(), page=new EventEmitter(), final=[], writes=[];
    const request=(resourceType,path="")=>session.emit("Fetch.requestPaused",{
      frameId:"frame",requestId:resourceType,request:{url:url+path,method:"GET"},resourceType
    });
    session.send=async()=>({frameTree:{frame:{id:"frame"}}});
    page.mainFrame=()=>"frame";
    page.url=()=>url;
    page.goto=async()=>{
      request("Document");
      page.emit("framenavigated","frame");
      if(outcome==="render")throw Error("Fixture failed");
      if(outcome==="disconnect"){
        client.writable=false;
        client.writableEnded=true;
        request("Script","late.js");
      }
    };
    page.waitForTimeout=async()=>{clock+=1000};
    page.evaluate=async()=>outcome==="empty"?null:{login:true,layout:[1]};
    page.screenshot=async()=>Buffer.from("image");
    client.writable=true;
    client.write=line=>{
      const {id,kind}=JSON.parse(line);
      writes.push(kind);
      pending.get(id)({mime:"text/html",data:"b2s="});
      pending.delete(id);
    };
    client.end=line=>{
      final.push(JSON.parse(line));
      // Socket.end() ends writes well before socket.destroyed becomes true.
      client.writable=false;
      client.writableEnded=true;
      request("Image","late.png");
    };
    const browser={
      newContext:async()=>({newPage:async()=>page,newCDPSession:async()=>session}),
      close:async()=>request("Script","after-close.js")
    };
    await capture({launch:async()=>browser},client,url,pending,true);
    assert.deepEqual(writes,["document"],outcome);
    assert.equal(pending.size,0);
    assert.equal(final.length,outcome==="disconnect"?0:1);
    if(outcome==="image")assert.ok(final[0].image);
    if(outcome==="empty"||outcome==="render")assert.equal(final[0].error,outcome);
  }
});

function bundle(version,runtime=image,source=`export function capture(){return "${version}"}`,domain=context){
  const message=Buffer.from(domain+JSON.stringify({version,runtime,source}));
  return Buffer.concat([sign(null,message,privateKey),message]).toString("base64");
}

test("a compatible signed capture and rollback only affect their own requests",async()=>{
  const old=bundle("1.0.0"),current=bundle("1.1.0");
  const a=await pick(old),b=await pick(current);
  assert.equal(b.capture(),"1.1.0");
  assert.notEqual(a.revision,b.revision);
  assert.equal((await pick(old)).capture(),"1.0.0");
  assert.equal((await pick()).version,image);
  assert.equal(b.capture(),"1.1.0");
});

test("unknown keys, tampering, incompatible releases and invalid modules use the bundled capture",async()=>{
  const base=await pick();
  const bad=Buffer.from(bundle("1.0.0"),"base64");
  bad[20]^=1;
  const fake=await selectCapture(bundle("1.0.0"));
  assert.equal(fake.issue,"signature");
  for(const [value,reason] of [
    [bad.toString("base64"),"signature"],
    [bundle("1.1.1","invalid"),"runtime"],
    [bundle("1.0.2",image,"export const value=1"),"module"],
    [bundle("1.0.0",image,"throw Error()","Other product"),"signature"],
    ["x".repeat(98305),"signature"],
    [{},"signature"]
  ]){
    const result=await pick(value);
    assert.equal(result.issue,reason);
    assert.equal(result.capture,base.capture);
    assert.equal(result.version,image);
  }
});
