-- Anonymous transport identities are local to a dataset, never to a player.
CREATE TABLE inbox_batches (
  dataset TEXT NOT NULL, batch_id TEXT NOT NULL, digest TEXT NOT NULL,
  receipt_id TEXT NOT NULL, received_at TEXT NOT NULL,
  record_count INTEGER NOT NULL, payload_bytes INTEGER NOT NULL,
  PRIMARY KEY(dataset,batch_id)
) WITHOUT ROWID;
CREATE TABLE inbox_records (
  dataset TEXT NOT NULL, record_id TEXT NOT NULL, digest TEXT NOT NULL,
  payload TEXT NOT NULL, received_at TEXT NOT NULL, first_batch TEXT NOT NULL,
  review_state TEXT NOT NULL DEFAULT 'pending_review',
  PRIMARY KEY(dataset,record_id),
  FOREIGN KEY(dataset,first_batch) REFERENCES inbox_batches(dataset,batch_id)
) WITHOUT ROWID;
CREATE INDEX inbox_review_scan ON inbox_records(dataset,review_state,record_id);
CREATE TABLE batch_items (
  dataset TEXT NOT NULL, batch_id TEXT NOT NULL, record_id TEXT NOT NULL,
  digest TEXT NOT NULL, ordinal INTEGER NOT NULL,
  PRIMARY KEY(dataset,batch_id,ordinal), UNIQUE(dataset,batch_id,record_id),
  FOREIGN KEY(dataset,batch_id) REFERENCES inbox_batches(dataset,batch_id),
  FOREIGN KEY(dataset,record_id) REFERENCES inbox_records(dataset,record_id)
) WITHOUT ROWID;
CREATE TRIGGER batch_identity BEFORE INSERT ON inbox_batches WHEN EXISTS (
  SELECT 1 FROM inbox_batches WHERE dataset=NEW.dataset AND batch_id=NEW.batch_id AND digest<>NEW.digest
) BEGIN SELECT RAISE(ABORT,'intake-id-conflict'); END;
CREATE TRIGGER record_identity BEFORE INSERT ON inbox_records WHEN EXISTS (
  SELECT 1 FROM inbox_records WHERE dataset=NEW.dataset AND record_id=NEW.record_id AND digest<>NEW.digest
) BEGIN SELECT RAISE(ABORT,'intake-id-conflict'); END;
