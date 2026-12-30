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
