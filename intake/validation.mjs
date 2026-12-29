import catalog from "../schema/catalog.schema.json" with { type: "json" };

export const ID = /^[0-9a-f]{32}$/u, SHA = /^[0-9a-f]{64}$/u;
export class Problem extends Error {
  constructor(status, code) { super(code); this.status = status; }
}
export function requireValue(ok, code = "invalid_record", status = 422) {
  if (!ok) throw new Problem(status, code);
}
const object = v => v !== null && typeof v === "object" && !Array.isArray(v);
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
function shape(v, allowed, required = allowed) {
  return object(v) && Object.keys(v).every(k => allowed.includes(k))
    && required.every(k => own(v, k));
}
export { shape };

// JSON.parse normally accepts repeated keys silently. Parse bounded JSON without
// discarding the original byte representation of catalog numbers (24 vs 24.0).
export function parseJson(s, canonical = false) {
  let p = 0;
  const jsonString = /"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/uy;
  const numeric = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/uy;
  function fail() { throw new Problem(400, "invalid_json"); }
  function skip() { if (!canonical) while (/[\x20\t\n\r]/u.test(s[p] ?? "!")) ++p; }
  function str() {
    jsonString.lastIndex = p; const m = jsonString.exec(s); if (!m) fail();
    p = jsonString.lastIndex; const value = JSON.parse(m[0]);
    if (canonical && JSON.stringify(value) !== m[0]) fail();
    return value;
  }
  function read(depth) {
    skip(); if (depth > 30) fail();
    if (s[p] === '"') return str();
    if (s[p] === "{") {
      ++p; skip(); const o = Object.create(null); let prev = "";
      if (s[p] === "}") { ++p; return o; }
      for (;;) {
        skip(); const key = str();
        if (own(o, key) || (canonical && prev !== "" && prev >= key)) fail();
        prev = key; skip(); if (s[p++] !== ":") fail(); o[key] = read(depth+1);
        skip(); const delim = s[p++]; if (delim === "}") return o; if (delim !== ",") fail();
      }
    }
    if (s[p] === "[") {
      const a = []; ++p; skip(); if (s[p] === "]") { ++p; return a; }
      for (;;) { a.push(read(depth+1)); skip(); const delim = s[p++]; if (delim === "]") return a; if (delim !== ",") fail(); }
    }
    for (const [word,v] of [["null",null],["true",true],["false",false]]) {
      if (s.startsWith(word,p)) { p += word.length; return v; }
    }
    numeric.lastIndex = p; const m = numeric.exec(s); if (!m) fail();
    p = numeric.lastIndex; const n = Number(m[0]); if (!Number.isFinite(n)) fail();
    if (canonical) {
      const token=m[0], asFloat=/[.eE]/u.test(token);
      let normalized;
      if (!asFloat) normalized=BigInt(token).toString();
      else if (n===0) normalized=Object.is(n,-0)?"-0.0":"0.0";
      else if (Math.abs(n)<1e-4 || Math.abs(n)>=1e16) {
        const [mantissa,exponent]=n.toExponential().split("e"),e=Number(exponent);
        normalized=mantissa+"e"+(e<0?"-":"+")+Math.abs(e).toString().padStart(2,"0");
      } else { normalized=n.toString(); if(!normalized.includes(".")) normalized+=".0"; }
      if(token!==normalized) fail();
    }
    return n;
  }
  const result = read(0); skip();
  if (canonical ? (p !== s.length-1 || s[p] !== "\n") : p !== s.length) fail();
  return result;
}
const privateText = /[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]|\\|\b[A-Z]:\/|(?:^|[\s:=])\/(?:[^/ ]+\/)|:\/\/|%[A-Z_]+%|[^\s@]+@[^\s@]+\.[^\s@]+|\b(?:gh[pousr]_|github_pat_|Bearer\s+|AKIA[A-Z0-9]{16}|7656119\d{10}|S-1-5-\d+-|GPU-[\da-f]{8}-)|\b(?:[A-F0-9]{2}:){5}[A-F0-9]{2}\b|\b[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\b|\b(?:token|secret|password|authorization|user_?name|machine_?id|serial_?number|(?:steam|account|device|user)_?id)\s*[:=]/iu;
const privateKey = /(?:token|secret|password|authorization|username|computername|hostname|serialnumber|machineid|steamid|accountid|deviceid|userid|email|filepath|ipaddress|macaddress|luid|uuid|apikey|sessionid)$/iu;
function publicValue(x) {
  if (typeof x === "string") return x.length <= 2048 && !privateText.test(x);
  if (Array.isArray(x)) return x.every(publicValue);
  if (!object(x)) return true;
  return Object.entries(x).every(([k,v]) => /^[A-Za-z0-9._-]{1,96}$/u.test(k)
    && !privateKey.test(k.replace(/[_.-]/gu,"")) && publicValue(v));
}
function valid(v,s) {
  if (s.$ref) return valid(v,catalog.$defs[s.$ref.split("/").pop()]);
  if (s.anyOf) return s.anyOf.some(c => valid(v,c));
  if (s.enum && !s.enum.includes(v) || own(s,"const") && v !== s.const) return false;
  const kind = v === null ? "null" : Array.isArray(v) ? "array" : typeof v;
  const types = Array.isArray(s.type) ? s.type : [s.type];
  if (s.type && !types.includes(kind) && !(types.includes("integer") && Number.isSafeInteger(v))) return false;
  if (typeof v === "number") return (s.minimum === undefined || v >= s.minimum) && (s.maximum === undefined || v <= s.maximum);
  if (typeof v === "string") return (!s.pattern || new RegExp(s.pattern,"u").test(v)) && v.length >= (s.minLength??0) && Array.from(v).length <= (s.maxLength??Infinity);
  if (Array.isArray(v)) return v.length >= (s.minItems??0) && v.length <= (s.maxItems??Infinity)
    && (!s.uniqueItems || new Set(v.map(x=>JSON.stringify(x))).size === v.length) && (!s.items || v.every(x=>valid(x,s.items)));
  if (!object(v)) return true;
  return (s.required??[]).every(k=>own(v,k)) && Object.entries(v).every(([k,c])=>
    own(s.properties??{},k) ? valid(c,s.properties[k]) : s.additionalProperties !== false &&
    (!object(s.additionalProperties) || valid(c,s.additionalProperties)));
}
const spec = (v,k) => valid(v,catalog.$defs[k]);
const maybe = (v,pred) => v === null || pred(v);
const short = v => spec(v,"short");
const identityFields = { platform:short, app_id:v=>typeof v==="string" && /^[0-9]{1,20}$/u.test(v),
 executable:v=>valid(v,catalog.$defs.game.properties.executables.items), exe_version:short, store_build:short,
 source_api:v=>spec(v,"api"), source_route:v=>spec(v,"route"), source_bits:v=>[32,64].includes(v),
 carrier_bits:v=>[32,64].includes(v), nexus_version:short, reshade_version:short, os_version:short,
 catalog_revision:v=>spec(v,"version"), matched_by:short };
function summary(v,id) {
  if (!shape(v,["report","identity","observations"])) return false;
  const {report:r,identity:i,observations:o}=v;
  if (!object(r) || r.report_id!==id || !object(i) ||
      !Object.entries(i).every(([k,x])=>own(identityFields,k) && maybe(x,identityFields[k]))) return false;
  if (r.game_id===null && !i.executable && !(i.platform && i.app_id)) return false;
  // A null game ID is a private mapping candidate, not a public v1 game ID.
  if (!spec(r.game_id===null?{...r,game_id:"unmapped"}:r,"report") || own(r,"notes") && r.notes!==null) return false;
  if (!shape(r.settings,["scene_feed","nr_requested","sr_requested","fg_requested"],[]) ||
      !Object.values(r.settings).every(x=>typeof x==="boolean")) return false;
  if (!shape(r.metrics,["base_fps","display_fps","p99_ms","latency_ms","board_power_w"],[])) return false;
  return Array.isArray(o) && o.every(x=>shape(x,["consumer","field","requested","actual","source","status","method"],
    ["consumer","field","requested","actual","source","status"]) && ["nr","sr","fg"].includes(x.consumer)
    && (spec(x.field,"field") || ["execution","display","reflex","hdr"].includes(x.field))
    && [x.requested,x.actual].every(z=>z===null || typeof z==="boolean") && maybe(x.source,short) && short(x.status)
    && (!own(x,"method") || maybe(x.method,short)));
}
export function validatePart(x) {
  requireValue(shape(x,["report_id","object_digest","part_index","part_count","kind","value"])
    && spec(x.report_id,"id") && SHA.test(x.object_digest) && Number.isSafeInteger(x.part_count) && x.part_count>0
    && Number.isSafeInteger(x.part_index) && x.part_index>=0 && x.part_index<x.part_count && publicValue(x));
  const v=x.value;
  if(x.kind==="summary") { requireValue(x.part_index===0 && summary(v,x.report_id)); return; }
  requireValue(x.part_index>0 && object(v) && Number.isSafeInteger(v.index) && v.index>=0);
  if(x.kind==="rule") {
    const r=v.rule;
    requireValue(shape(v,["index","rule"]) && spec(r,"rule") && shape(r.match,["calibrations"],[])
      && (!own(r.match,"calibrations") || Array.isArray(r.match.calibrations) && !r.match.calibrations.length)
      && r.sources.length===0 && r.history.length===0);
  } else if(x.kind==="calibrations") {
    requireValue(shape(v,["index","offset","events"]) && Number.isSafeInteger(v.offset) && v.offset>=0
      && Array.isArray(v.events) && v.events.length && v.events.every(e=>shape(e,["event_id","digest","outcome","field"])
      && typeof e.event_id==="string" && ID.test(e.event_id) && typeof e.digest==="string" && SHA.test(e.digest)
      && ["proof","conflict"].includes(e.outcome) && spec(e.field,"field")));
  } else requireValue(false);
}
