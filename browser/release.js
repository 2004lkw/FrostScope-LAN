// Only maintainer-signed modules for this image can replace the bundled capture.
// Each request selects its own module, so restart and rollback need no disk writes.
"use strict";
const {createHash,createPublicKey,verify}=require("node:crypto");
const {readFileSync}=require("node:fs");
const image=require("./package.json").version;
const context=Buffer.from("FrostScope screenshot release v1\n");
const publicKey=createPublicKey({
  format:"der",type:"spki",key:Buffer.from("302a300506032b6570032100"+
    "04981a7f4f3b0f6b20bbb63705fc716e471c211f222669c896da12fc0bc45e95","hex")
});
const revision=bytes=>createHash("sha256").update(bytes).digest("hex").slice(0,20);
const bundled=revision(readFileSync(require.resolve("./capture.mjs")));
function createSelector(key){
  let last;

  async function selectCapture(release){
    const base=async issue=>({capture:(await import("./capture.mjs")).capture,version:image,revision:bundled,issue});
    if(release==null)return base("");
    if(!release||typeof release!=="string"||release.length>98304)return base("signature");
    if(last&&release===last.release)return last.selected;
    try{
      const blob=Buffer.from(release,"base64");
      const signed=blob.subarray(64);
      if(blob.length<=64||!signed.subarray(0,context.length).equals(context)||
          !verify(null,signed,key,blob.subarray(0,64)))return base("signature");
      const {runtime,version,source}=JSON.parse(signed.subarray(context.length).toString("utf8"));
      if(runtime!==image)return base("runtime");
      if(typeof source!=="string"||!/^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(version))return base("signature");
      const id=revision(source);
      const mod=id===bundled?await import("./capture.mjs"):
        await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
      if(typeof mod.capture!=="function")return base("module");
      const selected={capture:mod.capture,version,revision:id,issue:""};
      last={release,selected};
      return selected;
    }catch{return base("module")}
  }
  return selectCapture;
}
module.exports={selectCapture:createSelector(publicKey),createSelector};
