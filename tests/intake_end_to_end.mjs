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
  const packets = JSON.parse(readFileSync(packetsPath, "utf8"));
  for (const packet of packets) {
    const res = await worker.fetch(new Request("http://127.0.0.1/v1/contributions", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(packet)
    }), {DB: binding});
    assert.equal(res.status, 200, await res.clone().text());
    const receipt = await res.json();
    assert.equal(receipt.status, "received");
    assert.equal(receipt.batch_id, packet.batch_id);
    assert.equal(receipt.digest, packet.digest);
    assert.equal(receipt.records.length, packet.records.length);
    accepted.push(receipt);
  }
  console.log(JSON.stringify(accepted));
} finally {
  db.close();
}
