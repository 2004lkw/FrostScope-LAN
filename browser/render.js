"use strict";
// Networkless renderer. The only transport is a Unix socket shared with the dashboard.
// No remote debugging port, persistent profile, mounted inventory or direct network access.
const {chromium}=require("playwright-core");
const fs=require("node:fs");
const net=require("node:net");
const readline=require("node:readline");
const os=require("node:os");
const version=require("./package.json").version;
const socketPath="/run/frostscope/browser.sock";
if(Object.values(os.networkInterfaces()).flat().some(i=>!i.internal)){
  throw Error("This service requires network_mode: none");
}
const {selectCapture}=require("./release.js");
let busy=false;
fs.rmSync(socketPath,{force:true});
const server=net.createServer(client=>{
  let started=false;
  const pending=new Map();
  client.setTimeout(35000,()=>client.destroy());
  client.on("error",()=>client.destroy());
  client.once("close",()=>{for(const receive of pending.values())receive(null);pending.clear()});
  const input=readline.createInterface({input:client,crlfDelay:Infinity});
  input.on("line",async line=>{
    try{
      if(line.length>12*1024*1024)return client.destroy();
      const request=JSON.parse(line);
      if(!started){
        started=true;
        const chosen=await selectCapture(request.release);
        if(client.destroyed)return;
        if(request.ping)return client.end(JSON.stringify({ready:true,version:chosen.version,
          image:version,managed:true,revision:chosen.revision,navigation:true,issue:chosen.issue})+"\n");
        if(busy)return client.end('{"error":"busy"}\n');
        if(!/^https?:\/\//.test(request.url))return client.destroy();
        busy=true;
        try{
          await chosen.capture(chromium,client,request.url,pending,request.navigation===true);
        }finally{busy=false}
      }else{
        const receive=pending.get(request.id);
        if(!receive)return client.destroy();
        pending.delete(request.id);
        receive(request);
      }
    }catch{client.destroy()}
  });
});
server.listen(socketPath,()=>{fs.chmodSync(socketPath,0o600);console.log("FrostScope browser ready")});
