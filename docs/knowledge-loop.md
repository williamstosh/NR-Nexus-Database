# Continuous public knowledge research

The Scene Feed and Haptics lanes share source discovery and scheduling, not
runtime schemas or data versions. Public GitHub Actions scans the registered
sources twice per day (UTC 03:17 and 15:17); Monday, Wednesday and Saturday at
05:37 it also searches the configured keyword families and follows public
README references. A manual dispatch uses the same code. The workflow has
read-only permissions: it does not approve, push, deploy, run external
source code, access private intake, or change a player's settings.

Each run emits a summary and a candidate queue. Unchanged registered inputs
do not download archives or create jobs; repeated discovery of the same
repository identity and revision creates no second job. A staged candidate
is evidence for investigation, not a runtime-capability claim. Upstream
license changes remain review items rather than being automatically adopted.
Haptics uses the existing reviewed adapters and an independent catalog;
prior Raw with no executable reader is tracked for further research. Before
the Haptics files are merged, its public keyword searches still produce
research candidates without assuming any runtime capability.

Public Scene Feed sources that only permit viewing or whose extractor is not
yet ready can be tracked by exact branch and reviewed revision under
scene-feed-references in sources/knowledge-tracking.json. Their canonical
repository identity is retained separately from formal projects and Raw.
A new revision produces a deduplicated reference-review job without fetching
source archives or projecting runtime data; update the reference pin only
after confirming the new public metadata and applicable rights. A source can
move to the formal project/pin/Raw transaction if independently reviewed
eligible evidence becomes available, removing the reference-only row.

## Coordinator

The authorized coordinator downloads the latest workflow artifact, verifies
the run and base commit, then merges its queue proposal into the durable
ledger. A queue row has an immutable semantic job key, intended lane,
source identity, revision, source evidence and task state. An existing
research/implementation owner must be checked against the actual task and
turn before resuming; never dispatch a duplicate because a wake occurred.
A source-failure row records the real error and retry time; independent
successful sources continue. No-change scans do not update the ledger. Only semantic deltas are emitted in public artifacts; coordinator-owned receipts and task identifiers are not echoed. Use an opaque public task reference in a public ledger, with private actual task/turn mapping in the authorized coordinator state.
If an artifact has expired, reproduce its proposal from the pinned public
revision; keep private evidence in the authorized private intake instead.

Example commands from the database root (choose a D-project staging directory
on Windows; use the normal runner temporary directory on Linux):

```sh
python -B tools/knowledge_loop.py --mode both --out <staging> --cache <owned-cache>
python -B tools/knowledge_queue.py --ledger sources/knowledge-queue.json merge <staging>/queue.json
python -B tools/knowledge_queue.py --ledger sources/knowledge-queue.json transition <job-key> queued running <actual-task-receipt.json>
```

The coordinator must use normal authorized Git transactions on the latest
database head; preserve existing unpushed data and separate active development
branches. Queue status alone is not an approval. A real receipt records
actual task identity, review/execution state, and proof references. For
accepted work, use an independent reviewer and exact candidate/source digests,
actual validation outputs, and the published baseline. Unknown or conflicting
facts remain research candidates; old verified scope is not invalidated
without corresponding evidence. Use existing private intake tools for
private submissions; never copy those originals to public artifacts. The
authorized private coordinator's daily cadence uses the existing
`intake_review.py pull/inspect/apply` (Scene Feed) and
`haptics_intake.py pull/inspect/apply` (Haptics) with the maintainer's
private read/access credentials and durable private ledger. See
[private intake review](intake-review.md). Only independently verified
accepted public projections can join the public catalog. Do not put private
credentials, raw bundles, review ledgers or player details into this public
workflow or its artifacts.

## Projection and data release

Scene Feed reuses the existing source extractors, `project_research.py`,
`upstream.py`, `build.py` and `wiki.py`. A reviewed candidate can update
the Raw file and both source locks as one recoverable transaction. Use a
separate temporary transaction journal outside public data, and serialize
repository writes. The receipt binds the actual candidate digest, prior Raw
digest (null for a new source), exact revision, reviewer and proof references.

```sh
python -B tools/knowledge_adopt.py --journal <staging>/transaction.json --candidate <staging>/candidate.json --review <independent-review.json>
# New source: include --branch <actual-reviewed-tracking-branch>.
# If interrupted: use --recover with the same journal before retrying.
python -B tools/project_research.py --apply
python -B tools/knowledge_publish.py --lane scene-feed --out <receipt-dir> verify --previous <last-published-snapshot>
```

Haptics continues its real source-specific refresh, reviewed Raw adoption,
profile review/revoke and independent `haptics.py` validation, not a Scene
Feed proxy. The existing reader stages the real source/pin/profile impact;
the coordinator independently reviews the exact prospective catalog and
adopts the verified Raw, pin, authoring profile, index and runtime snapshot
as one recoverable transaction:

```sh
python -B tools/knowledge_haptics_adopt.py --stage <reader-staging> --profiles <reviewed-proposals.json> --previous <last-published-haptics.json>
python -B tools/knowledge_haptics_adopt.py --stage <reader-staging> --profiles <reviewed-proposals.json> --previous <last-published-haptics.json> --review <independent-receipt.json> --journal <private-journal.json>
# Research-only new source without executable reader:
python -B tools/knowledge_haptics_adopt.py --research-source <validated-public-raw.json>
# Recovery uses the original journal; it does not require the source artifact:
python -B tools/knowledge_haptics_adopt.py --recover-only --journal <private-journal.json>
```

The independent receipt must bind the exact preview's input and output
digests. These Haptics commands become available with the actual Haptics
production catalog tools. Source observation, replay, game events, physical device reports
and player feedback keep their existing distinct meanings. New executable
readers or runtime adapters are source-code tasks, not JSON scripts.

The public workflow does not publish any result. Once the authorized
coordinator has a reviewed data-only change, verifies local/project CI
against the exact current proposed tree, and performs the normal authorized
publication, check the actual public bytes and version:

```sh
python -B tools/knowledge_publish.py --lane scene-feed --out <receipt-dir> readback --receipt <receipt-dir>/verify.json
```

Use the independent haptics lane for its own snapshot when merged. A failed
readback stays pending; do not generate a duplicate version. Raw-only
changes can keep a runtime version unchanged. Do not overwrite live
products or existing published data.
