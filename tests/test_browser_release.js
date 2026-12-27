"use strict";
const assert=require("node:assert/strict");
const {test}=require("node:test");
const {generateKeyPairSync,sign}=require("node:crypto");
const {selectCapture,createSelector}=require("../browser/release.js");
const image=require("../browser/package.json").version;
const {privateKey,publicKey}=generateKeyPairSync("ed25519");
const pick=createSelector(publicKey);
const context="FrostScope screenshot release v1\n";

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
