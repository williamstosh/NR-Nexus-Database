// Exercise the production fetch handler and actual migration against Python
// canonical packets. No credentials, external endpoint or alternate validator.
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import worker from "../intake/worker.mjs";

const [path, packetsPath] = process.argv.slice(2);
assert.ok(path && packetsPath);
const db = new DatabaseSync(path);
try {
  db.exec("PRAGMA foreign_keys=ON");
  db.exec(readFileSync(new URL("../intake/migrations/0001_inbox.sql", import.meta.url), "utf8"));
  const binding = {
    prepare: q => ({ bind: (...p) => [q, p] }),
    async batch(operations) {
      db.exec("BEGIN");
      try {
        const rows = operations.map(([q, p]) => ({success: true, results: db.prepare(q).all(...p)}));
        db.exec("COMMIT");
        return rows;
      } catch (err) {
        db.exec("ROLLBACK");
        throw err;
      }
    }
  };
  let accepted = [];
  const samples = [];
  const packets = JSON.parse(readFileSync(packetsPath, "utf8"));
  for (const packet of packets) {
    const cpu = process.cpuUsage();
    const tick = performance.now();
    const res = await worker.fetch(new Request("http://127.0.0.1/v1/contributions", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(packet)
    }), {DB: binding});
    const used = process.cpuUsage(cpu);
    samples.push({wire: Buffer.byteLength(JSON.stringify(packet)), cpu: (used.user + used.system) / 1000,
                  wall: performance.now() - tick});
    assert.equal(res.status, 200, await res.clone().text());
    const receipt = await res.json();
    assert.equal(receipt.status, "received");
    assert.equal(receipt.batch_id, packet.batch_id);
    assert.equal(receipt.digest, packet.digest);
    assert.equal(receipt.records.length, packet.records.length);
    accepted.push(receipt);
  }
  const percentile = (key, p) => [...samples].sort((a,b) => a[key]-b[key])[Math.ceil(p*samples.length)-1][key];
  const totals = Object.fromEntries(["inbox_batches", "inbox_records", "batch_items"].map(table =>
    [table, db.prepare("SELECT count(*) AS n FROM " + table).get().n]));
  const storage = db.prepare("SELECT page_count * page_size AS bytes FROM pragma_page_count(), pragma_page_size()").get().bytes;
  console.log(JSON.stringify({receipts: accepted, local_measurements: {batch_count: samples.length,
    sqlite_rows: totals, sqlite_bytes: storage, p95_wire_bytes: percentile("wire", .95),
    aggregate_node_cpu_ms: +samples.reduce((sum,s) => sum+s.cpu,0).toFixed(2),
    p95_node_wall_ms: +percentile("wall",.95).toFixed(2)}}));
} finally {
  db.close();
}
