"""Source-only snapshots, scoped invalidation and failure recovery. No network or real adapters."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog as db
import research as r

FIRST = "Malla-h/WotRUpscaler"
SECOND = "cdozdil/UnityUpscalerBridge"
A, B, C = "a" * 40, "b" * 40, "c" * 40


def row(key, path):
    return {"id": key, "name": "Example", "reason": "Observed in source", "license": "MIT",
            "paths": [path], "match": {"phase": "display"}, "fields": [
                {"field": "exposure-history", "kind": "new-observation", "value": "relative",
                 "score": 98, "path": path, "line": 1, "detail": {"scales": [1, 2]}}]}


class ResearchTests(unittest.TestCase):
    __name__ = "example"
    VERSION = 1

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.output = self.root / r.DIRECTORY
        self.path = r.target(self.output, FIRST)
        self.records = [row("left", "left.cpp"), row("right", "right.cpp")]
        self.files = {"left.cpp": "first", "right.cpp": "second", "LICENSE": "notice"}
        self.visits = []
        self.snapshot(A)
        imports = patch.object(r.importlib, "import_module", return_value=self)
        self.load_adapter = imports.start()
        self.addCleanup(imports.stop)

    def extract(self, src):
        self.visits.append(src.project)
        for name in src.files:
            if name.endswith(".h"):
                src.text(name)
        return self.records

    def snapshot(self, revision, project=FIRST):
        with ZipFile(r.cache_path(self.root, project), "w") as archive:
            archive.comment = revision.encode()
            for path, contents in self.files.items():
                archive.writestr(path, contents)

    def update(self, revision, projects=(FIRST,), **options):
        result = r.run(self.root, dict.fromkeys(projects, revision), projects, self.output, **options)
        return result["changes"].get(FIRST)

    def raw(self):
        return db.read_json(self.path)

    def test_offline_projection_no_source_or_adapter_and_explicit_replay(self):
        self.update(A)
        before = self.path.read_bytes()
        r.save(self.root / r.PROJECTS.relative_to(db.ROOT), {FIRST: "main"})
        r.save(self.root / r.LOCK.relative_to(db.ROOT), {FIRST: A})
        self.load_adapter.reset_mock()
        self.VERSION += 1
        self.records[0]["fields"][0]["value"] = "absolute"
        with patch.object(r, "Source", side_effect=AssertionError("archive read")):
            self.assertEqual(list(r.sources(self.root)), [self.raw()])
            self.assertIsNone(self.update(A))
            copy = self.root / "copy"
            summary = r.run(None, {FIRST: A}, [FIRST], copy, base=self.output)["summary"]
            self.assertEqual(summary["reused_jobs"], 2)
            self.assertEqual(before, r.target(copy, FIRST).read_bytes())
            with self.assertRaises(db.Invalid):
                r.run(None, {FIRST: B}, [FIRST], self.output)
        self.load_adapter.assert_not_called()
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(self.update(A, replay=True)["changed"], ["left", "right"])
        self.assertEqual(self.visits, [FIRST, FIRST])
        self.assertEqual(self.raw()["jobs"]["left"]["facts"]["fields"][0]["value"], "absolute")
        r.save(self.root / r.LOCK.relative_to(db.ROOT), {FIRST: B})
        with self.assertRaises(db.Invalid):
            list(r.sources(self.root))

    def test_unknown_semantics_and_conflicting_observations_survive(self):
        fields = self.records[0]["fields"]
        fields.append(fields[0] | {"value": "absolute", "score": 85.5})
        self.records.append(row("document", "README.md"))
        self.files["README.md"] = "notes"
        self.snapshot(A)
        self.update(A)
        jobs = self.raw()["jobs"]
        facts = jobs["left"]["facts"]["fields"]
        self.assertEqual([f["value"] for f in facts], ["relative", "absolute"])
        self.assertEqual(facts[1]["detail"], fields[1]["detail"])
        self.assertNotIn("score", facts[0])
        self.assertNotIn("confidence", facts[0])
        self.assertEqual(facts[1]["research_confidence"], {"basis": "source-artifact", "score": 85.5})
        document = jobs["document"]["facts"]["fields"][0]
        self.assertEqual(document["research_confidence"]["basis"], "source-document")

    def test_only_changed_project_and_job_advance_citations(self):
        self.snapshot(A, SECOND)
        self.update(A, (FIRST, SECOND))
        self.visits.clear()
        original = self.raw()
        self.files.update({"left.cpp": "updated", "unrelated.txt": "ignore"})
        self.snapshot(B)
        result = r.run(self.root, {FIRST: B, SECOND: A}, [FIRST, SECOND], self.output)
        self.assertEqual(self.visits, [FIRST])
        self.assertEqual(result["changes"][FIRST]["changed"], ["left"])
        self.assertEqual(result["summary"]["reused_jobs"], 3)
        self.assertEqual(self.raw()["jobs"]["right"], original["jobs"]["right"])
        self.assertEqual(self.raw()["jobs"]["left"]["source_commit"], B)
        self.files["unrelated.txt"] = "changed"
        self.snapshot(C)
        self.assertEqual(self.update(C)["reused"], 2)
        self.assertEqual(self.raw()["commit"], C)
        self.assertEqual(self.raw()["jobs"]["right"]["source_commit"], A)

    def test_adopt_only_selected_sources_and_rollback_evidence_on_lock_conflict(self):
        pins = self.root / "proposal.json"
        self.update(A)
        r.save(pins, {FIRST: A, SECOND: A})
        self.files["left.cpp"] = "new"
        self.snapshot(B)
        r.run(self.root, {FIRST: B, SECOND: C}, [FIRST], self.output, adopt=pins)
        self.assertEqual(db.read_json(pins), {FIRST: B, SECOND: A})
        self.assertEqual(self.raw()["commit"], B)
        self.snapshot(C)
        write = db.write_atomic

        def conflict(path, contents):
            if path == self.path:
                write(pins, r.encode({FIRST: B, SECOND: C}))
            write(path, contents)

        with patch.object(db, "write_atomic", side_effect=conflict), self.assertRaises(db.Invalid):
            self.update(C, adopt=pins)
        self.assertEqual(db.read_json(pins), {FIRST: B, SECOND: C})
        self.assertEqual(self.raw()["commit"], B)

    def test_first_generation_lock_reuses_independent_evidence(self):
        self.update(A)
        old = self.raw()
        groups = {"repository": db.digest(old["files"])}
        for job in old["jobs"].values():
            job["dependency_digest"] = r.dependency_digest(1, old["files"], job["paths"], groups)
        r.save(self.path, old)
        self.assertIsNone(self.update(A))
        self.files["left.cpp"] = "different"
        self.snapshot(B)
        self.assertEqual(self.update(B)["changed"], ["left"])
        self.assertEqual(self.raw()["jobs"]["right"]["source_commit"], A)
        self.assertIsNone(self.update(B))

    def test_shared_and_module_dependencies_and_retirement(self):
        self.records = [row("one", "src/games/one/a.cpp"), row("two", "Source/Games/two/b.cpp")]
        self.files = {"src/games/one/a.cpp": "a", "Source/Games/two/b.cpp": "b", "Shaders/two/nested.h": "c",
                      "Source/Core/common.h": "core", "include/common.h": "shared"}
        self.snapshot(A)
        self.update(A)
        for revision, path, expected in [(B, "Shaders/two/nested.h", ["two"]),
                                         (C, "Source/Core/common.h", ["one", "two"]),
                                         ("d" * 40, "include/common.h", ["one", "two"])]:
            self.files[path] = "changed"
            self.snapshot(revision)
            self.assertEqual(self.update(revision)["changed"], expected)
        self.records[0] = row("replacement", "src/games/one/a.cpp")
        delta = self.update("d" * 40, replay=True)
        self.assertEqual((delta["added"], delta["retired"], delta["reused"]), (["replacement"], ["one"], 1))

    def test_license_scope_attribution_and_acknowledgement(self):
        self.records[0] = row("left", "module/left.cpp")
        self.files.update({"module/left.cpp": "module", "module/LICENSE": "license",
                           "unrelated/COPYING": "separate project"})
        self.snapshot(A)
        self.update(A)
        old = self.path.read_bytes()
        self.assertNotIn("unrelated/COPYING", self.raw()["files"])
        self.files["module/LICENSE"] = "update"
        self.snapshot(B)
        with self.assertRaisesRegex(db.Invalid, "module/LICENSE"):
            self.update(B)
        self.assertEqual(self.path.read_bytes(), old)
        accepted = self.update(B, review_licenses=True)
        self.assertEqual(accepted["changed"], ["left"])
        self.assertEqual(accepted["license_changes"], ["module/LICENSE"])
        self.files["THIRD_PARTY_NOTICES.md"] = "new notice"
        self.snapshot(C)
        with self.assertRaisesRegex(db.Invalid, "THIRD_PARTY_NOTICES"):
            self.update(C)
        self.update(C, review_licenses=True)
        for change in ({"license": "Other"}, {"licenses": {"module/left.cpp": "Other"}},
                       {"fields": [self.records[0]["fields"][0] | {"license": "Other"}]}):
            self.records[0] = row("left", "module/left.cpp") | change
            with self.assertRaisesRegex(db.Invalid, "module/left.cpp"):
                self.update(C, replay=True)
        self.assertEqual(self.raw()["jobs"]["left"]["facts"]["license"], "MIT")

    def test_new_module_terms_and_renamed_attributions_require_review(self):
        self.records[0] = row("left", "Shaders/Example/frame.hlsl")
        self.files["Shaders/Example/frame.hlsl"] = "frame"
        self.snapshot(A)
        self.update(A)
        terms = "Shaders/Example/Engine EULA.txt"
        self.files[terms] = "terms"
        self.snapshot(B)
        with self.assertRaisesRegex(db.Invalid, "Engine EULA"):
            self.update(B)
        self.assertEqual(self.update(B, review_licenses=True)["changed"], ["left"])
        self.records[0].update(id="renamed", license="New-License")
        with self.assertRaisesRegex(db.Invalid, "frame.hlsl"):
            self.update(B, replay=True)
        self.assertNotIn("renamed", self.raw()["jobs"])

    def test_path_hash_and_fact_validation(self):
        self.update(A)
        for path in ["../dir", "/abs", "a//b", "a/./b", "a/../b", "C:dir", "a\\b", "a\tb", "\0", None]:
            with self.subTest(path=path):
                self.assertFalse(r.safe_path(path))
        for obj, key, value in [("files", "left.cpp", "0" * 64), ("files", "left.cpp", "e" * 63),
                                ("job", "paths", ["right.cpp"]), ("job", "source_commit", "z" * 40),
                                ("job", "version", True), ("job", "fact_digest", "bad"),
                                ("job", "dependency_digest", None), ("field", "path", "missing.cpp"),
                                ("field", "line", False), ("field", "research_confidence", {"score": 101}),
                                ("field", "value", "")]:
            with self.subTest(key=key):
                data = self.raw()
                job = data["jobs"]["left"]
                parts = {"files": data["files"], "job": job, "field": job["facts"]["fields"][0]}
                parts[obj][key] = value
                if obj == "field":
                    job["fact_digest"] = db.digest(job["facts"])
                with self.assertRaises(db.Invalid):
                    r.check(data, FIRST, A)

    def test_conflicts_and_stale_pins_leave_prior_bytes(self):
        self.update(A)
        before = self.path.read_bytes()
        failures = [([], "coverage"), ([self.records[0]] * 2, "duplicate"),
                    ([row("absent", "absent.cpp")], "cited file")]
        for records, message in failures:
            with patch.object(self, "records", records), self.assertRaisesRegex(db.Invalid, message):
                self.update(A, replay=True)
        self.records[0]["fields"][0]["line"] = 2
        with self.assertRaisesRegex(db.Invalid, "outside"):
            self.update(A, replay=True)
        self.records.pop(0)
        self.files["left.cpp"] = "changed but no longer cited"
        self.snapshot(A)
        with self.assertRaisesRegex(db.Invalid, "changed bytes"):
            self.update(A, replay=True)
        del self.files["left.cpp"]
        self.snapshot(A)
        with self.assertRaisesRegex(db.Invalid, "missing file"):
            self.update(A, replay=True)
        with self.assertRaisesRegex(db.Invalid, "revision not pinned"):
            self.update(B)
        with self.assertRaisesRegex(db.Invalid, "duplicate"):
            self.update(A, (FIRST, FIRST))
        with self.assertRaisesRegex(db.Invalid, "overwrite"):
            self.update(A, report=self.path)
        with self.assertRaisesRegex(db.Invalid, "overwrite"):
            self.update(A, report=r.target(self.output, SECOND))
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_old_snapshot_is_not_treated_as_a_first_import(self):
        self.output.mkdir(parents=True)
        for payload in [b'{"commit": "a", "commit": "b"}', b"null", b"{}"]:
            self.path.write_bytes(payload)
            with self.assertRaises(db.Invalid):
                self.update(A)
            self.assertEqual(self.path.read_bytes(), payload)
        self.assertEqual(self.visits, [])

    def test_late_failure_and_concurrent_edit_preserve_prior_output(self):
        self.update(A)
        original = self.path.read_bytes()
        self.snapshot(B)
        self.snapshot(A, SECOND)
        with self.assertRaises(db.Invalid):
            self.update(B, (FIRST, SECOND))
        self.assertEqual(self.path.read_bytes(), original)
        self.snapshot(B, SECOND)
        other = r.target(self.output, SECOND)
        report = self.root / "diff.json"
        write = db.write_atomic

        def fail_report(path, data):
            if path == report:
                raise OSError("full")
            write(path, data)

        with patch.object(db, "write_atomic", side_effect=fail_report), self.assertRaises(OSError):
            self.update(B, (FIRST, SECOND), report=report)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(other.exists())
        edit = original + b"\n"

        def edit_in_parallel(src):
            write(self.path, edit)
            return self.records

        with patch.object(self, "extract", side_effect=edit_in_parallel):
            with self.assertRaisesRegex(db.Invalid, "changed during extraction"):
                self.update(B)
        self.assertEqual(self.path.read_bytes(), edit)
        self.assertFalse((self.output / ".research.lock").exists())


if __name__ == "__main__":
    unittest.main()
