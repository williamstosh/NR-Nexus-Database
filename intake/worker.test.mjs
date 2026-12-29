import { test } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, mkdtempSync, rmSync, rmdirSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { once } from "node:events";
import { createServer } from "node:http";
import worker,{sha,MAX_BYTES} from "./worker.mjs";
import {parseJson} from "./validation.mjs";

const sql=readFileSync(new URL("./migrations/0001_inbox.sql",import.meta.url),"utf8");
const sort=x=>Array.isArray(x)?x.map(sort):x&&typeof x==="object"?Object.fromEntries(Object.keys(x).sort().map(k=>[k,sort(x[k])])):x;
const canonical=x=>JSON.stringify(sort(x))+"\n";
const hex=i=>i.toString(16).padStart(32,"0");
const database=(file=":memory:")=>{
  const s=new DatabaseSync(file);
  s.exec("PRAGMA foreign_keys=ON");
  return {s,prepare:q=>({bind:(...p)=>[q,p]}),async batch(ops){
    s.exec("BEGIN");try{
      const out=ops.map(([q,p])=>({success:true,results:s.prepare(q).all(...p)}));
      s.exec("COMMIT");return out;
    }catch(e){s.exec("ROLLBACK");throw e;}
  }};
};
const summary=()=>{
  const result={status:"unknown",depth:null,motion:null};
  return {identity:{platform:"steam",app_id:"12345",executable:"Test.exe"},
    observations:[{consumer:"sr",field:"depth",requested:true,actual:true,source:"native",status:"consumed"}],
    report:{report_id:"synthetic",game_id:"synthetic-game",date:"2025-09-02",game_build:"1.0",nexus_build:"3.0",
      hardware:{gpu:"测试 GPU",driver:"123.42"},api:"dx12",route:"native",settings:{scene_feed:false},
      resolution:{render:null,output:[3840,2160]},hdr:null,results:{nr:result,sr:result,fg:result},
      metrics:{p99_ms:8.33},evidence_ids:[],source:"community"}};
};
async function piece(v=summary(),id=1) {
  const obj=await sha(canonical({...v,rules:[]}));
  const payload=canonical({object_digest:obj,report_id:v.report.report_id,kind:"summary",value:v,part_index:0,part_count:1});
  return {record_id:hex(id),digest:await sha(payload),payload};
}
async function wrap(records,n=1) {return {intake_schema:1,dataset:"scene-feed",batch_id:hex(n),
  digest:await sha(canonical(records.map(r=>[r.record_id,r.digest]))),records};}
function req(body,url="/v1/contributions",headers={}) {
  return new Request("http://127.0.0.1"+url,{method:"POST",headers:{"content-type":"application/json",...headers},body:typeof body==="string"?body:JSON.stringify(body)});
}
test("SQLite transaction; receipt is persistent, replayable across restart and precise across batches",async(t)=>{
  const dir=mkdtempSync(join(tmpdir(),"nexus-intake-")),path=join(dir,"inbox.sqlite");let db=database(path);db.s.exec(sql);
  t.after(()=>{db.s.close();rmSync(path);rmdirSync(dir);});
  const r=await piece(),b=await wrap([r]),a=await worker.fetch(req(b),{DB:db});assert.equal(a.status,200);
  const accepted=await a.json();assert.equal(accepted.records[0].status,"accepted");
  db.s.close();db=database(path);
  const again=await worker.fetch(req(b),{DB:db});assert.deepEqual(await again.json(),accepted);
  const cross=await worker.fetch(req(await wrap([r],2)),{DB:db});assert.equal((await cross.json()).records[0].status,"duplicate");
  const different=summary();different.report.metrics.p99_ms=15;
  const changed=await piece(different);
  for(const collision of [await wrap([changed]),await wrap([await piece(summary(),4),changed],3)]){
    const result=await worker.fetch(req(collision),{DB:db});assert.equal(result.status,409);
  }
  assert.equal(db.s.prepare("SELECT count(*) AS n FROM inbox_batches").get().n,2);
  assert.equal(db.s.prepare("SELECT count(*) AS n FROM inbox_records").get().n,1);
  assert.equal(db.s.prepare("SELECT payload FROM inbox_records").get().payload,r.payload);
  const batch=await wrap([r],20),replays=await Promise.all(Array.from({length:8},()=>worker.fetch(req(batch),{DB:db}).then(v=>v.json())));
  assert.equal(new Set(replays.map(x=>x.receipt_id)).size,1);
  t.diagnostic("Persisted SQLite including indexes: "+statSync(path).size+" bytes");
});
test("checks data before storage, denies private reads and does not invent a failed receipt",async()=>{
  const db=database();db.s.exec(sql);
  try{
    const send=async b=>worker.fetch(req(b),{DB:db}),r=await piece(),b=await wrap([r]);
    for(const [assign,status] of [
      [v=>v.identity.device_id="private",422], [v=>v.identity.executable="C:\\Private\\Game.exe",422],
      [v=>v.report.notes="private note",422], [v=>v.identity.app_id="76561198012345678",422],
      [v=>v.report.hardware.gpu="person@example.org",422], [v=>v.report.settings.anything="secret",422],
      [v=>v.report.game_id=null,200], [v=>{v.report.game_id=null;v.identity={};},422]]){
      const v=summary();assign(v);assert.equal((await send(await wrap([await piece(v,4)],5))).status,status);
    }
    for(const [input,status] of [
      [{...b,intake_schema:2},422],[{...b,dataset:"future"},422],[{...b,digest:"0".repeat(64)},422],
      [{...b,records:[r,r]},422],[{...b,records:[{...r,digest:"0".repeat(64)}]},422],
      ['{"intake_schema":1,"intake_schema":1}',400],["x".repeat(MAX_BYTES+1),413]]){
      assert.equal((await send(input)).status,status);
    }
    assert.equal((await worker.fetch(req(b,"/v1/contributions",{"content-type":"text/plain"}),{DB:db})).status,415);
    assert.equal((await worker.fetch(new Request("http://127.0.0.1/v1/contributions"),{DB:db})).status,405);
    assert.equal((await worker.fetch(new Request("http://127.0.0.1/v1/contributions/records"),{DB:db})).status,404);
    for (const [reason,status] of [["quota exhausted",429],["disk unavailable",503]]) {
      const broken={...db,batch:async()=>{throw Error(reason)}},response=await worker.fetch(req(b),{DB:broken});
      assert.equal(response.status,status);assert.ok(response.headers.get("Retry-After"));assert.equal((await response.json()).receipt_id,undefined);
    }
    assert.throws(()=>parseJson('{"a":1,"a":2}\n',true));
  }finally{db.s.close();}
});
test("local HTTP POST reaches the real receiver and transaction without a client account",async(t)=>{
  const db=database();db.s.exec(sql);
  const http=createServer(async (input,output)=>{
    const chunks=[];for await(const c of input) chunks.push(c);
    const res=await worker.fetch(req(Buffer.concat(chunks).toString(),input.url,input.headers),{DB:db});
    output.writeHead(res.status,Object.fromEntries(res.headers));output.end(await res.text());
  });
  http.listen(0,"127.0.0.1");await once(http,"listening");
  t.after(async()=>{await new Promise(ok=>http.close(ok));db.s.close();});
  const b=await wrap([await piece()]),res=await fetch("http://127.0.0.1:"+http.address().port+"/v1/contributions",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(b),redirect:"error"});
  assert.equal(res.status,200);const receipt=await res.json();
  assert.equal(db.s.prepare("SELECT receipt_id FROM inbox_batches").get().receipt_id,receipt.receipt_id);
});
