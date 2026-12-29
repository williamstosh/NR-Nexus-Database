import { ID, SHA, Problem, parseJson, requireValue, shape, validatePart } from "./validation.mjs";

export const MAX_BYTES=256*1024, MAX_RECORDS=16;
const bytes = new TextEncoder();
export async function sha(s) {
  const data=await crypto.subtle.digest("SHA-256",bytes.encode(s));
  return [...new Uint8Array(data)].map(b=>b.toString(16).padStart(2,"0")).join("");
}
const json=(data,status,extra={})=>Response.json(data,{status,headers:{"Cache-Control":"no-store",...extra}});
async function readBody(req) {
  requireValue(req.headers.get("content-type")?.split(";")[0].trim().toLowerCase()==="application/json","content_type",415);
  requireValue(!req.headers.has("content-encoding")||req.headers.get("content-encoding")==="identity","content_encoding",415);
  requireValue(Number(req.headers.get("content-length")??0)<=MAX_BYTES,"batch_too_large",413);
  requireValue(req.body,"empty_request",400);
  const reader=req.body.getReader(),decoder=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true});
  let size=0,text="";
  try {
    for(;;) {
      const {done,value}=await reader.read();
      if(done) break;
      if((size+=value.byteLength)>MAX_BYTES){ await reader.cancel(); throw new Problem(413,"batch_too_large"); }
      text+=decoder.decode(value,{stream:true});
    }
    text+=decoder.decode();
  } catch(e) {if(e instanceof Problem) throw e; throw new Problem(400,"invalid_utf8");}
  finally{reader.releaseLock();}
  return [parseJson(text),size];
}
function ident(value,pattern){return typeof value==="string" && pattern.test(value);}
async function checkBatch(b) {
  requireValue(shape(b,["intake_schema","dataset","batch_id","digest","records"]),"invalid_envelope");
  requireValue(b.intake_schema===1,"unsupported_intake_schema");
  requireValue(b.dataset==="scene-feed","unsupported_dataset");
  requireValue(ident(b.batch_id,ID) && ident(b.digest,SHA) && Array.isArray(b.records) && b.records.length>0,"invalid_envelope");
  requireValue(b.records.length<=MAX_RECORDS,"too_many_records",413);
  const seen=new Set(), descriptors=[];
  for(const r of b.records) {
    requireValue(shape(r,["record_id","digest","payload"]) && ident(r.record_id,ID) && !seen.has(r.record_id)
      && ident(r.digest,SHA) && typeof r.payload==="string");
    seen.add(r.record_id);
    validatePart(parseJson(r.payload,true));
    requireValue(await sha(r.payload)===r.digest,"record_digest_mismatch");
    descriptors.push([r.record_id,r.digest]);
  }
  requireValue(await sha(JSON.stringify(descriptors)+"\n")===b.digest,"batch_digest_mismatch");
}
async function receive(db,b,size) {
  const args=[b.dataset,b.batch_id], time=new Date().toISOString();
  const bind=(q,...p)=>db.prepare(q).bind(...p);
  const ops=[bind("INSERT INTO inbox_batches(dataset,batch_id,digest,received_at,record_count,payload_bytes,receipt_id) VALUES(?,?,?,?,?,?,?) ON CONFLICT(dataset,batch_id) DO NOTHING",
    ...args,b.digest,time,b.records.length,size,crypto.randomUUID().replaceAll("-",""))];
  for(const [i,r] of b.records.entries()) {
    ops.push(bind("INSERT INTO inbox_records(dataset,record_id,digest,payload,received_at,first_batch) VALUES(?,?,?,?,?,?) ON CONFLICT(dataset,record_id) DO NOTHING",
      b.dataset,r.record_id,r.digest,r.payload,time,b.batch_id));
    ops.push(bind("INSERT INTO batch_items(dataset,batch_id,record_id,digest,ordinal) VALUES(?,?,?,?,?) ON CONFLICT(dataset,batch_id,ordinal) DO NOTHING",
      ...args,r.record_id,r.digest,i));
  }
  ops.push(bind("SELECT digest,receipt_id FROM inbox_batches WHERE dataset=? AND batch_id=?",...args),
    bind("SELECT i.record_id,i.digest,CASE WHEN r.first_batch=i.batch_id THEN 'accepted' ELSE 'duplicate' END AS status FROM batch_items i JOIN inbox_records r ON r.dataset=i.dataset AND r.record_id=i.record_id WHERE i.dataset=? AND i.batch_id=? ORDER BY i.ordinal",...args));
  // A D1 batch is one transaction; a conflict must roll back the other pieces.
  const result=await db.batch(ops), header=result.at(-2)?.results?.[0], items=result.at(-1)?.results;
  if(result.some(x=>x.success===false) || header?.digest!==b.digest || !ident(header?.receipt_id,ID)
    || items?.length!==b.records.length || !items.every((x,i)=>x.record_id===b.records[i].record_id && x.digest===b.records[i].digest)) throw Error("unconfirmed transaction");
  return {intake_schema:1,dataset:b.dataset,batch_id:b.batch_id,digest:header.digest,receipt_id:header.receipt_id,status:"received",records:items};
}
export default {async fetch(request,env) {
  const url=new URL(request.url);
  if(url.pathname!=="/v1/contributions" || url.search) return json({error:"not_found"},404);
  if(request.method!=="POST") return json({error:"method_not_allowed"},405,{Allow:"POST"});
  try {
    const [batch,size]=await readBody(request);
    await checkBatch(batch);
    return json(await receive(env.DB,batch,size),200);
  } catch(e) {
    if(e instanceof Problem) return json({error:e.message},e.status);
    const detail=String(e?.message??"")+" "+String(e?.cause?.message??"");
    if(detail.includes("intake-id-conflict")) return json({error:"identity_conflict"},409);
    if(/too many requests|rate.limit|quota|daily limit|overloaded/iu.test(detail)) return json({error:"intake_busy"},429,{"Retry-After":"60"});
    return json({error:"intake_unavailable"},503,{"Retry-After":"30"});
  }
}};
