"""Synthetic end-to-end fixture; no real device, game or external approval."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from importlib.util import find_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
if find_spec("haptics") is None:
    raise unittest.SkipTest("Haptics lane is not merged into this checkout")
import knowledge_haptics_adopt as adopter

import catalog as db
import haptics as hp
import haptics_review as review
import haptics_research as raw
import haptics_upstream as upstream
import haptics_extractors as readers
import research
import test_haptics_upstream as fixture_module
SID, NEXT = fixture_module.SID, fixture_module.NEXT


class StagedProjection(unittest.TestCase):
    def test_unmapped_public_source_adoption_and_tracking_without_runtime(self):
        import knowledge_loop as loop
        fixture = fixture_module.Upstream()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root, old_source = fixture.root, fixture.source
        gid = "red-dead-redemption-2"
        research.save(root/"data/identities"/(gid+".json"), dict(
            game_id=gid, name=dict(en="Synthetic story", zh="Synthetic story"),
            app_id=None, platforms=["steam"], executables=["Fixture.exe"],
            references=["https://example.org/"]))
        tuning = dict(grip_strength=100, trigger_strength=100, audio_strength=60, trigger_start=25, texture=50)
        proposal = dict(profile=dict(profile_id="existing-profile", game_id=gid, game_build=None,
                         revision=1, history=[], adapter="none", evidence="research", recipes=[],
                         source_ids=[SID], tuning=tuning),
                         review=dict(reason="Synthetic established source", replay={},
                                     inputs=[dict(source_id=SID, fact_id=old_source["facts"][0]["id"])]))
        existing, _ = review.prepare([proposal], raw.read_sources(root))
        research.save(root/hp.SOURCE, dict(data_version=1, game_ids=[gid], profiles=existing, revocations=[]))
        previous = hp.build(root)
        old_paths = (raw.RAW/(SID+".json"), raw.UPSTREAM, hp.SOURCE, hp.SNAPSHOT, raw.INDEX)
        originals = {p: db.read_bytes(root/p) for p in old_paths}
        source = dict(source_id="fixture-public-research", kind="public-source", project="Example/HapticFacts",
                      url="https://github.com/Example/HapticFacts", revision="a"*40, license="Reference facts",
                      credit="Synthetic public author", reference="https://github.com/Example/HapticFacts/tree/"+"a"*40,
                      terms="facts", facts=[dict(id="new-device", category="unmapped-signal", game_id=gid,
                         observation="Synthetic factual source describes a controller event.",
                         limitations="No Nexus reader or independent device proof.", details={"signal":"future"})])
        new_raw = raw.RAW/(source["source_id"]+".json")
        scratch = root/"new-research.json"
        prior_file = root/"previous.json"
        receipt_file = root/"independent-review.json"
        journal = root/"research-transaction.json"
        research.save(scratch, source)
        research.save(prior_file, previous)

        # Use the actual command line for both read-only inspect and adoption.
        command = [sys.executable, "-B", adopter.__file__, "--root", str(root), "--research-source", str(scratch),
                   "--previous", str(prior_file)]
        def run(*args):
            return db.parse(subprocess.run(command+list(args), capture_output=True, text=True, check=True).stdout.encode())
        try:
            expected = run()
        except subprocess.CalledProcessError as exc:
            self.fail(exc.stderr)
        self.assertIsNone(expected["prior"][new_raw.as_posix()])
        self.assertEqual(expected["data_version"], 1)
        self.assertFalse((root/new_raw).exists())
        self.assertEqual(originals, {p: db.read_bytes(root/p) for p in originals})
        receipt = dict(decision="accepted", reviewer="synthetic fixture reviewer",
                       proof_refs=["fixture:public-reference-facts"], expected=expected)
        research.save(receipt_file, receipt)
        stage = dict(kind="research-only", candidate=source)
        write = db.write_atomic
        interrupted = False

        def fail_index(path, payload):
            nonlocal interrupted
            if Path(path) == root/raw.INDEX and not interrupted:
                interrupted = True
                self.assertTrue((root/new_raw).is_file())
                raise OSError("synthetic index interruption")
            return write(path,payload)

        with patch.object(db,"write_atomic",side_effect=fail_index), self.assertRaisesRegex(OSError,"index interruption"):
            adopter.adopt(root,journal,stage,[],[],receipt,previous)
        self.assertTrue(interrupted)
        self.assertFalse((root/new_raw).exists())
        self.assertFalse(journal.exists())
        self.assertEqual(originals,{p:db.read_bytes(root/p) for p in originals})
        self.assertEqual(run("--journal",str(journal),"--review",str(receipt_file)), {"adopted":True})
        self.assertEqual(run("--journal",str(journal),"--review",str(receipt_file)), {"adopted":False})
        self.assertEqual(hp.build(root,verify=True), previous)
        for p in old_paths[:-1]:
            self.assertEqual(db.read_bytes(root/p), originals[p])
        self.assertEqual(db.read_json(root/new_raw), source)
        projection = db.read_json(root/raw.INDEX)
        self.assertEqual(projection["sources"][source["source_id"]]["facts"]["new-device"]["status"],"research")
        self.assertEqual(projection["sources"][source["source_id"]]["facts"]["new-device"]["profiles"],[])
        research.save(root/"sources/community-projects.json", {})
        research.save(root/"sources/community-revisions.json", {})
        items = loop.registered(root, ["haptics"], [source["source_id"]])
        self.assertEqual(len(items),1)
        self.assertTrue(items[0]["manual"])
        self.assertEqual(items[0]["pinned"], source["revision"])
        changed = loop.track_one(items[0],root,root/"cache",root/"out",resolve=lambda *_:"b"*40,
                                 github=lambda *_: {"full_name":source["project"], "id":1234,
                                     "default_branch":"main", "private":False, "license":{"spdx_id":"MIT"}})
        self.assertEqual(changed["status"],"changed")
        self.assertEqual(changed["event"]["reason"],"haptics-new-reader")

        # New source revision is a Raw-only research update; it remains
        # unprojected and independent of active, pinned, and private inputs.
        refreshed = deepcopy(source)
        refreshed["revision"]="b"*40
        refreshed["reference"]="https://github.com/Example/HapticFacts/tree/"+"b"*40
        refreshed["facts"][0]["details"]["signal"]="changed-future"
        research.save(scratch,refreshed)
        with self.assertRaises(subprocess.CalledProcessError):
            run("--journal",str(journal),"--review",str(receipt_file))
        revised = run()
        self.assertEqual(revised["data_version"],1)
        research.save(receipt_file,dict(receipt,expected=revised))
        self.assertEqual(run("--journal",str(journal),"--review",str(receipt_file)),{"adopted":True})
        self.assertEqual(hp.build(root,verify=True),previous)
        for bad in (old_source, source|{"kind":"measurement"}, source|{"terms":"unknown"},
                    refreshed|{"project":"Example/OtherProject"}, source|{"kind":"community"}):
            with self.subTest(bad=bad["kind"]), self.assertRaises(db.Invalid):
                adopter.plan(root,dict(kind="research-only",candidate=bad),previous=previous)
        # A reviewed reader cannot be replaced by research-only data even
        # when the proposed update happens to carry the same source id.
        self.assertEqual(db.read_bytes(root/raw.UPSTREAM), originals[raw.UPSTREAM])
        self.assertEqual(db.read_bytes(root/(raw.RAW/(SID+".json"))), originals[raw.RAW/(SID+".json")])
        private = deepcopy(refreshed)
        private["facts"][0]["details"]["device_id"] = "personal-device"
        with self.assertRaises(db.Invalid):
            adopter.plan(root,dict(kind="research-only",candidate=private),previous=previous)
        private = deepcopy(refreshed)
        private["facts"][0]["details"]["reference"] = "https://example.org/private?token=secret"
        with self.assertRaises(db.Invalid):
            adopter.plan(root,dict(kind="research-only",candidate=private),previous=previous)

        # A no-reader source can later be independently reviewed for a
        # legitimate research profile through existing authoring APIs.
        # A research-only refresh must not then invalidate that active proof.
        active = deepcopy(proposal)
        active["profile"].update(profile_id="reviewed-research", source_ids=[source["source_id"]])
        active["review"]["inputs"]=[dict(source_id=source["source_id"],fact_id="new-device")]
        _, approved = review.prepare(active,raw.read_sources(root))
        review.update(root,candidate=active,reviewed=approved)
        active_snapshot = hp.build(root)
        last = deepcopy(refreshed)
        last["revision"]="c"*40
        last["reference"]="https://github.com/Example/HapticFacts/tree/"+"c"*40
        last["facts"][0]["details"]["signal"]="changed-again"
        with self.assertRaisesRegex(db.Invalid,"upstream or fact changed"):
            adopter.plan(root,dict(kind="research-only",candidate=last),previous=active_snapshot)
        self.assertEqual(hp.build(root,verify=True),active_snapshot)
        self.assertEqual(db.read_json(root/new_raw),refreshed)
    def test_source_refresh_reviewed_projection_and_scoped_withdrawal(self):
        fixture = fixture_module.Upstream()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root, source = fixture.root, fixture.source
        gid = "red-dead-redemption-2"
        research.save(root / "data/identities" / (gid+".json"), dict(
            game_id=gid, name=dict(en="Synthetic story", zh="Synthetic story"),
            app_id=None, platforms=["steam"], executables=["Fixture.exe"],
            references=["https://example.org/"]))
        source["facts"].extend([
            dict(id="fixture.signal", game_id=gid, category="telemetry", observation="Fixture shot event.",
                 limitations="Synthetic replay; no device.", details=dict(adapter="rdr2", signals=["shot"])),
            dict(id="fixture.binding", game_id=gid, category="effect_rule", observation="Fixture cue mapping.",
                 limitations="Synthetic replay only.", details=dict(actions=[], grips=[dict(signal="shot", cue="a", scale_pct=100)]))
        ])
        research.save(root / raw.RAW / (SID+".json"), raw.validate_source(source))
        other = dict(source_id="unaffected", kind="curated", project="Fixture", license="MIT",
                     credit="Synthetic", revision="1", reference="Synthetic independent preference", url="https://example.org/",
                     terms="original", facts=[dict(id="tuning", game_id=gid, category="tuning",
                           observation="Independent preference", limitations="Not event evidence.", details={})])
        research.save(root / raw.RAW / "unaffected.json", raw.validate_source(other))
        tuning = dict(grip_strength=100, trigger_strength=100, audio_strength=60, trigger_start=25, texture=50)
        profile = dict(profile_id="fixture-story", game_id=gid, game_build=None, history=[],
                       revision=1, adapter="rdr2", evidence="replay", source_ids=[SID],
                       recipes="rdr2-story", tuning=tuning)
        refs = [dict(source_id=SID, fact_id=fid) for fid in ("fixture.signal", "fixture.binding",
                "rdr2.weapon-class.sidearm", "rdr2.weapon.weapon_test", "rdr2.haptic.a")]
        proposal = dict(profile=profile, review=dict(inputs=refs, reason="Synthetic offline replay vectors",
                   replay={"shot.left": [[0,0],[100,100]], "shot.right": [[0,0],[100,100]]}))
        independent = dict(profile=profile | dict(profile_id="fixture-preference", adapter="none",
                           evidence="research", recipes=[], source_ids=["unaffected"],
                           tuning=tuning | {"grip_strength": 80}),
                           review=dict(inputs=[dict(source_id="unaffected", fact_id="tuning")],
                                       reason="Synthetic independent tuning", replay={}))
        sources = raw.read_sources(root)
        entries, _ = review.prepare([proposal, independent], sources)
        library = dict(data_version=1, game_ids=[gid], profiles=entries, revocations=[])
        research.save(root / hp.SOURCE, library)
        before = hp.build(root)
        old = db.index(before["profiles"], "profile_id")
        self.assertEqual({r["gain_pct"] for r in old["fixture-story"]["recipes"]}, {100})
        baseline = {p: db.read_bytes(root/p) for p in (hp.SOURCE, hp.SNAPSHOT, raw.INDEX, raw.UPSTREAM, raw.RAW/(SID+".json"))}

        fixture.cues["a"]["layers"][0]["amp"] = 0.25
        fixture.cues["new"] = {"layers": [{"type": "future", "threshold": 17}]}
        research.save(fixture.snapshot / readers.HAPTICS, fixture.cues)
        staged = upstream.refresh(root, SID, snapshot=fixture.snapshot, commit=NEXT)
        self.assertEqual(staged["report"]["replayed"], [readers.HAPTICS])
        self.assertEqual(staged["report"]["direct_profiles"], ["fixture-story"])
        self.assertEqual(staged["report"]["profiles_to_review"], ["fixture-story"])
        stage = root / "staged"
        upstream.stage(root, stage, staged)
        self.assertEqual(baseline, {p: db.read_bytes(root/p) for p in baseline})
        candidate = db.read_json(stage / "candidate.json")
        proposed_sources = sources | {SID: candidate}
        self.assertEqual(db.index(candidate["facts"], "id")["rdr2.haptic.new"]["details"]["recipe"], fixture.cues["new"])
        with self.assertRaisesRegex(db.Invalid, "upstream or fact changed"):
            hp.project(root, library, proposed_sources)

        # Preview exact revised facts in isolated fixture; this deterministic
        # offline reviewer is a test, not a real user's approval.
        updated = deepcopy(proposal)
        updated["profile"].update(revision=2, history=hp.revision_history(old["fixture-story"]))
        updated["review"]["replay"] = {"shot.left": [[0,0],[100,25]], "shot.right": [[0,0],[100,25]]}
        with self.assertRaisesRegex(db.Invalid, "replay amplitude mismatch"):
            review.prepare(updated | {"review": updated["review"] | {"replay": proposal["review"]["replay"]}}, proposed_sources)
        accepted, digest = review.prepare(updated, proposed_sources)
        proposed = library | {"data_version":2, "profiles": [accepted[0], entries[1]]}
        projected, index = hp.project(root, proposed, proposed_sources)
        hp.verify_transition(before, projected, withdrawals=[])
        current = db.index(projected["profiles"], "profile_id")
        self.assertEqual({r["gain_pct"] for r in current["fixture-story"]["recipes"]}, {25})
        self.assertEqual(current["fixture-story"]["evidence"], "replay")
        self.assertEqual(current["fixture-preference"], old["fixture-preference"])
        self.assertEqual(index["sources"][SID]["facts"]["rdr2.haptic.new"]["status"], "research")

        expected, targets = adopter.plan(root, staged, [updated], previous=before)
        self.assertEqual(expected["data_version"], 2)
        receipt = dict(decision="accepted", reviewer="synthetic fixture reviewer",
                       proof_refs=["fixture:offline-replay"], expected=expected)
        journal = root/"transaction.json"
        # Approval for a different prospective result cannot make any write.
        wrong = deepcopy(receipt)
        wrong["expected"]["target"][hp.SNAPSHOT.as_posix()] = "0"*64
        with self.assertRaisesRegex(db.Invalid, "stale Haptics review"):
            adopter.adopt(root, journal, staged, [updated], [], wrong, before)
        self.assertEqual(baseline, {p: db.read_bytes(root/p) for p in baseline})

        original_write = db.write_atomic
        interrupted = False

        def fail_once(path, payload):
            nonlocal interrupted
            if Path(path) == root/raw.UPSTREAM and not interrupted:
                interrupted = True
                raise OSError("synthetic interrupted source adoption")
            return original_write(path, payload)

        with patch.object(db, "write_atomic", side_effect=fail_once):
            with self.assertRaisesRegex(OSError, "synthetic interrupted"):
                adopter.adopt(root, journal, staged, [updated], [], receipt, before)
        self.assertTrue(interrupted)
        self.assertFalse(journal.exists())
        self.assertEqual(baseline, {p: db.read_bytes(root/p) for p in baseline})

        # Simulate a stopped process with a prepared journal and only its
        # first write applied; restart the real CLI without any stage path.
        pending = []
        for path, value in targets.items():
            before_bytes = baseline[path]
            after_bytes = db.canonical(value) if path == hp.SNAPSHOT else research.encode(value)
            if before_bytes != after_bytes:
                pending.append(dict(path=path.as_posix(), before=adopter.transaction.pack(before_bytes),
                                    after=adopter.transaction.pack(after_bytes)))
        research.save(journal, dict(state="prepared", files=pending))
        db.write_atomic(root/pending[0]["path"], adopter.transaction.unpack(pending[0]["after"]))
        cli_result = subprocess.run([sys.executable, "-B", adopter.__file__, "--root", str(root),
                                     "--journal", str(journal), "--recover-only"],
                                    capture_output=True, text=True, check=True)
        self.assertEqual(db.parse(cli_result.stdout.encode()), {"recovered": True})
        self.assertFalse(journal.exists())
        self.assertEqual(baseline, {p: db.read_bytes(root/p) for p in baseline})

        self.assertTrue(adopter.adopt(root, journal, staged, [updated], [], receipt, before))
        second = hp.build(root, verify=True)
        self.assertEqual(second, projected)
        self.assertFalse(adopter.adopt(root, journal, staged, [updated], [], receipt, before))
        self.assertEqual(hp.build(root, verify=True), second)
        self.assertFalse(journal.exists())
        same = upstream.refresh(root, SID, snapshot=fixture.snapshot, commit=NEXT)
        self.assertEqual(same["report"]["status"], "unchanged")
        stable, _ = adopter.plan(root, same, previous=second)
        self.assertEqual(stable["data_version"], 2)
        stable_receipt = dict(receipt, expected=stable)
        self.assertFalse(adopter.adopt(root, journal, same, [], [], stable_receipt, second))
        withdrawal = [dict(profile_id="fixture-story", revision=2, reason="Synthetic scoped counterevidence")]
        next_expected, _ = adopter.plan(root, same, withdrawals=withdrawal, previous=second)
        self.assertEqual(next_expected["data_version"], 3)
        self.assertTrue(adopter.adopt(root, journal, same, [], withdrawal, dict(receipt, expected=next_expected), second))
        third = hp.build(root, verify=True)
        self.assertEqual(third["profiles"], [old["fixture-preference"]])
        self.assertEqual(third["revocations"], [dict(profile_id="fixture-story", revision=2, reason="Synthetic scoped counterevidence")])
        with self.assertRaises(db.Invalid):
            hp.verify_transition(third, second | {"data_version":4})
        self.assertEqual(hp.build(root, verify=True), third)
        # Once no projected profile consumes this source, a lawful Raw-only
        # refresh updates the source lock/index without bumping runtime v3.
        fixture.cues["new"]["layers"][0]["threshold"] = 22
        research.save(fixture.snapshot / readers.HAPTICS, fixture.cues)
        research_only = upstream.refresh(root, SID, snapshot=fixture.snapshot, commit="d"*40)
        raw_plan, _ = adopter.plan(root, research_only, previous=third)
        self.assertEqual(raw_plan["data_version"], 3)
        self.assertTrue(adopter.adopt(root, journal, research_only, [], [], dict(receipt, expected=raw_plan), third))
        self.assertEqual(hp.build(root, verify=True), third)
        self.assertEqual(db.read_json(root/raw.UPSTREAM)["sources"][SID]["commit"], "d"*40)
        self.assertFalse(adopter.adopt(root, journal, research_only, [], [], dict(receipt, expected=raw_plan), third))


if __name__ == "__main__":
    unittest.main()
