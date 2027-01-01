"""Incremental public tracking, durable queue, and source-adoption transaction tests."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import catalog as db
import research
import knowledge_loop as loop
import knowledge_queue as queue
import knowledge_adopt as adoption

FIRST="Malla-h/WotRUpscaler"
SECOND="cdozdil/UnityUpscalerBridge"
NEW="Example/PublicResearch"
A,B="a"*40,"b"*40


def row(key,path):
    return {"id":key,"name":"Example","reason":"Observed source","license":"MIT",
            "paths":[path],"match":{},"fields":[{"field":"motion","kind":"new-observation",
            "value":"relative","score":98,"path":path,"line":1}]}


class Extractor:
    VERSION=1
    __name__="fixture"
    def extract(self,src):
        return [row("left","left.cpp"),row("right","right.cpp")]


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        self.cache=self.root/"cache"
        self.cache.mkdir()
        self.out=self.root/"out"
        self.extractor=Extractor()
        self.files={"left.cpp":"a","right.cpp":"b","LICENSE":"MIT"}
        for project in (FIRST,SECOND):
            self.snapshot(project,A)
            with loop.sources.Source(self.cache,project) as source:
                raw=research.scan(source,self.extractor)
            research.save(research.target(self.root/research.DIRECTORY,project),raw)
        research.save(self.root/"sources/community-projects.json",{FIRST:"main",SECOND:"main"})
        research.save(self.root/"sources/community-revisions.json",{FIRST:A,SECOND:A})

    def snapshot(self,project,sha):
        with ZipFile(loop.sources.cache_path(self.cache,project),"w") as f:
            f.comment=sha.encode()
            for p,v in self.files.items():
                f.writestr(p,v)

    def test_changed_project_and_raw_role_reuse(self):
        original=db.read_json(research.target(self.root/research.DIRECTORY,FIRST))
        self.files["left.cpp"]="new"
        self.snapshot(FIRST,B)
        item=loop.registered(self.root,["scene-feed"])[0]
        self.assertEqual(item["project"],FIRST)
        with patch.object(loop.importlib,"import_module",return_value=self.extractor):
            result=loop.track_one(item,self.root,self.cache,self.out,resolve=lambda *_:B)
        self.assertEqual(result["status"],"changed")
        event=result["event"]
        self.assertEqual(event["affected"],["left"])
        candidate=db.read_json(self.out/event["staging_ref"])
        self.assertEqual(candidate["jobs"]["right"],original["jobs"]["right"])
        self.assertEqual(db.read_json(item["raw"]),original)
        review=dict(decision="accepted",candidate_digest=db.digest(candidate),
                    prior_digest=db.digest(original),source_revision=B,
                    reviewer="fixture-independent-review",proof_refs=["fixture-source-proof"])
        self.assertTrue(adoption.adopt(self.root,self.root/"journal",candidate,review))

    def test_new_reader_identity_replays_same_pinned_source(self):
        class Replacement(Extractor):
            __name__="replacement"
        item=loop.registered(self.root,["scene-feed"])[0]
        with patch.object(loop.importlib,"import_module",return_value=Replacement()):
            changed=loop.track_one(item,self.root,self.cache,self.out,resolve=lambda *_:A)
        self.assertEqual(changed["event"]["kind"],"reader-updated")
        raw=db.read_json(self.out/changed["event"]["staging_ref"])
        self.assertEqual(raw["extractor"],"replacement")
        self.assertEqual(raw["commit"],A)

    def test_unchanged_and_isolated_failure(self):
        items=loop.registered(self.root,["scene-feed"])
        with patch.object(loop.importlib,"import_module",return_value=self.extractor),patch.object(loop.sources,"fetch") as fetch:
            result=loop.track_one(items[0],self.root,self.cache,self.out,resolve=lambda *_:A)
        fetch.assert_not_called()
        self.assertEqual(result["status"],"unchanged")
        def track(item,*_):
            if item["project"]==FIRST:
                raise HTTPError("https://api.github.com",429,"limited",{"Retry-After":"60"},None)
            return {"status":"changed","revision":B,"event":loop.source_event(
                item,B,"changed",[B],reason="source-review")}
        result=loop.scan(self.root,self.out,self.cache,["scene-feed"],tracker=track)
        self.assertEqual((result["changed"],result["retry"],result["new_jobs"]),(1,1,2))
        self.assertEqual(result["results"][0]["failure"]["retry_after"],"60")
        proposed=db.read_json(self.out/"queue.json")
        merged=queue.merge({},proposed); job=next(k for k,v in merged.items() if v["kind"]=="changed")
        queue.transition(merged,job,"queued","running",{"reason":"actual task","task_id":"fixture-task"})
        self.assertEqual(queue.merge(merged,proposed)[job]["state"],"running")
        with self.assertRaises(db.Invalid):
            queue.transition(merged,job,"queued","running",{"reason":"duplicate","task_id":"other"})
        # A subsequent scan must preserve task ownership and emit no private
        # coordinator receipt or task ID in public artifacts.
        ledger=self.root/"ledger.json"
        research.save(ledger,merged)
        result=loop.scan(self.root,self.root/"second-run",self.cache,["scene-feed"],
                         tracker=track,queue_path=ledger)
        self.assertEqual(result["new_jobs"],0)
        self.assertEqual(db.read_json(self.root/"second-run"/"queue.json"),{})
        self.assertEqual(db.read_json(ledger)[job]["task_id"],"fixture-task")

    def test_reviewed_equal_fact_citation_keeps_current_dependency(self):
        original=db.read_json(research.target(self.root/research.DIRECTORY,FIRST))
        self.files["left.cpp"]="different dependency but same extracted fact"
        self.snapshot(FIRST,B)
        with loop.sources.Source(self.cache,FIRST) as source:
            candidate=research.scan(source,self.extractor,original)
        receipt=dict(decision="accepted",candidate_digest=db.digest(candidate),
                     prior_digest=db.digest(original),source_revision=B,reviewer="fixture reviewer",
                     proof_refs=["synthetic source comparison"],equivalent_jobs=["left"])
        self.assertEqual(candidate["jobs"]["left"]["source_commit"],B)
        self.assertTrue(adoption.adopt(self.root,self.root/"journal",candidate,receipt))
        adopted=db.read_json(research.target(self.root/research.DIRECTORY,FIRST))
        self.assertEqual(adopted["commit"],B)
        self.assertEqual(adopted["jobs"]["left"]["source_commit"],A)
        self.assertEqual(adopted["jobs"]["left"]["dependency_digest"],candidate["jobs"]["left"]["dependency_digest"])
        self.assertFalse(adoption.adopt(self.root,self.root/"journal",candidate,receipt))

    def test_reviewed_line_relocation_preserves_original_claim_and_rejects_semantic_change(self):
        original=db.read_json(research.target(self.root/research.DIRECTORY,FIRST))
        self.files["left.cpp"]="\n\na"
        self.snapshot(FIRST,B)
        with loop.sources.Source(self.cache,FIRST) as source:
            candidate=research.scan(source,self.extractor,original)
        new=candidate["jobs"]["left"]
        new["facts"]["fields"][0]["line"]=3
        new["fact_digest"]=db.digest(new["facts"])
        receipt=dict(decision="accepted",candidate_digest=db.digest(candidate),
                     prior_digest=db.digest(original),source_revision=B,reviewer="fixture reviewer",
                     proof_refs=["exact reviewed line relocation"],equivalent_jobs=["left"])
        new["facts"]["fields"][0]["value"]="unrelated-motion"
        new["fact_digest"]=db.digest(new["facts"])
        with self.assertRaisesRegex(db.Invalid,"different facts or reader"):
            adoption.adopt(self.root,self.root/"journal",candidate,receipt|{"candidate_digest":db.digest(candidate)})
        self.assertEqual(db.read_json(research.target(self.root/research.DIRECTORY,FIRST)),original)
        new["facts"]["fields"][0]["value"]="relative"
        new["fact_digest"]=db.digest(new["facts"])
        self.assertTrue(adoption.adopt(self.root,self.root/"journal",candidate,receipt))
        adopted=db.read_json(research.target(self.root/research.DIRECTORY,FIRST))
        prior=original["jobs"]["left"]
        self.assertEqual(adopted["jobs"]["left"]["facts"],prior["facts"])
        self.assertEqual(adopted["jobs"]["left"]["fact_digest"],prior["fact_digest"])
        self.assertEqual(adopted["jobs"]["left"]["source_commit"],A)
        self.assertEqual(adopted["jobs"]["left"]["dependency_digest"],new["dependency_digest"])
        self.assertEqual(adopted["commit"],B)
        self.assertFalse(adoption.adopt(self.root,self.root/"journal",candidate,receipt))

    def test_reference_only_tracks_distinct_fork_revision_without_source_fetch_or_raw(self):
        project="Example/PublicFork"
        meta=dict(source_id="github:1234",project=project,branch="main",license_hint="NOASSERTION",
                  fork=True,parent_id=12)
        research.save(self.root/loop.SETTINGS,{"scene-feed-references":{project:{
            "pinned":A,"source_identity":meta}}})
        reference,=loop.registered(self.root,["scene-feed"],selected=[project])
        self.assertTrue(reference["reference_only"])
        self.assertEqual(reference["source_identity"],meta)
        self.assertNotIn("raw",reference)
        with patch.object(loop.sources,"fetch") as fetch:
            self.assertEqual(loop.track_one(reference,self.root,self.cache,self.out,
                                           resolve=lambda *_:A)["status"],"unchanged")
            tracker=lambda item,root,cache,out:loop.track_one(item,root,cache,out,resolve=lambda *_:B)
            result=loop.scan(self.root,self.out,self.cache,["scene-feed"],selected=[project],tracker=tracker)
            fetch.assert_not_called()
            self.assertEqual((result["changed"],result["new_jobs"]),(1,1))
            delta=db.read_json(self.out/"queue.json")
            event,=delta.values()
            self.assertEqual(event["reason"],"reference-revision-review")
            self.assertEqual(event["revision"],B)
            self.assertEqual(event["source_id"],meta["source_id"])
            self.assertNotIn("staging_ref",event)
            ledger=self.root/"reference-queue.json"; research.save(ledger,delta)
            repeat=loop.scan(self.root,self.root/"second-reference",self.cache,["scene-feed"],
                             selected=[project],tracker=tracker,queue_path=ledger)
            self.assertEqual(repeat["new_jobs"],0)
            fetch.assert_not_called()
        self.assertFalse(research.target(self.root/research.DIRECTORY,project).exists())

    def test_unknown_field_and_new_source_transaction(self):
        self.snapshot(NEW,B)
        with loop.sources.Source(self.cache,NEW) as source:
            candidate=research.scan(source,self.extractor)
        receipt=dict(decision="accepted",candidate_digest=db.digest(candidate),prior_digest=None,
                     source_revision=B,reviewer="fixture-review",proof_refs=["known source"])
        journal=self.root/"journal"
        # Simulate a process interruption by retaining the actual prepared journal and
        # only the first new Raw write; no exception-based rollback is used here.
        raw=research.target(self.root/research.DIRECTORY,NEW)
        projects=self.root/"sources/community-projects.json"
        pins=self.root/"sources/community-revisions.json"
        p_before=projects.read_bytes(); r_before=pins.read_bytes()
        changes=[(raw,None,research.encode(candidate)),(projects,p_before,research.encode(
            db.read_json(projects)|{NEW:"main"})),(pins,r_before,research.encode(db.read_json(pins)|{NEW:B}))]
        db.write_atomic(journal,research.encode({"state":"prepared","files":[
            dict(path=p.relative_to(self.root).as_posix(),before=adoption.pack(before),after=adoption.pack(after))
            for p,before,after in changes]}))
        db.write_atomic(raw,changes[0][2])
        self.assertTrue(adoption.recover(self.root,journal))
        self.assertFalse(raw.exists())
        self.assertEqual(projects.read_bytes(),p_before)
        self.assertEqual(pins.read_bytes(),r_before)
        self.assertTrue(adoption.adopt(self.root,journal,candidate,receipt,"main"))
        rows={r["repository"]:r for r in research.sources(self.root)}
        self.assertEqual(rows[NEW]["jobs"]["right"]["facts"]["fields"][0]["kind"],"new-observation")
        self.assertFalse(journal.exists())
        self.assertFalse(adoption.adopt(self.root,journal,candidate,receipt,"main"))
        item=next(x for x in loop.registered(self.root,["scene-feed"]) if x["project"]==NEW)
        changed=loop.track_one(item,self.root,self.cache,self.out,resolve=lambda *_: A)
        self.assertEqual(changed["event"]["kind"],"new-reader")
        self.assertEqual(db.read_json(raw)["commit"],B)

    def test_retry_recovers_without_losing_another_job(self):
        def failed(item,*_):
            raise HTTPError("https://api.github.com",429,"limited",{"Retry-After":"0"},None)
        result=loop.scan(self.root,self.out,self.cache,["scene-feed"],tracker=failed)
        self.assertEqual(result["retry"],2)
        ledger=self.root/"ledger.json"
        original=db.read_json(self.out/"queue.json")
        research.save(ledger,original)
        result=loop.scan(self.root,self.root/"recovered",self.cache,["scene-feed"],
                         tracker=lambda *_:{"status":"unchanged","revision":A},queue_path=ledger)
        self.assertEqual(result["unchanged"],2)
        merged=queue.merge(original,db.read_json(self.root/"recovered"/"queue.json"))
        self.assertEqual({r["state"] for r in merged.values()},{"closed"})

    def test_source_retry_does_not_echo_or_overwrite_owned_receipt(self):
        def failure(*_):
            raise HTTPError("https://api.github.com",429,"limited",{"Retry-After":"0"},None)
        loop.scan(self.root,self.out,self.cache,["scene-feed"],tracker=failure)
        rows=db.read_json(self.out/"queue.json")
        owned=next(iter(rows))
        queue.transition(rows,owned,"retry","running",{"reason":"private coordinator proof sentinel","task_id":"opaque-private-owner"})
        ledger=self.root/"ledger.json"
        research.save(ledger,rows)
        report=loop.scan(self.root,self.root/"next",self.cache,["scene-feed"],tracker=failure,queue_path=ledger)
        public=db.read_json(self.root/"next"/"queue.json")
        self.assertNotIn(owned,public)
        self.assertNotIn("private coordinator proof sentinel", (self.root/"next"/"queue.json").read_text("utf8"))
        self.assertEqual(queue.merge(rows,public)[owned]["task_id"],"opaque-private-owner")
        self.assertEqual(queue.merge(rows,public)[owned]["state"],"running")

    def test_discovered_reference_survives_failed_ref_lookup(self):
        item={"lane":"scene-feed","source_id":"github:123","project":NEW,
              "branch":"main","license_hint":"unknown","fork":False,"parent_id":None,
              "queries":["generic query"]}
        result=loop.scan(self.root,self.out,self.cache,["scene-feed"],mode="discover",
                         discovery=lambda *_:([item],[]))
        self.assertEqual(result["new_jobs"],1)
        ledger=self.root/"ledger.json"
        pending=db.read_json(self.out/"queue.json")
        row=next(iter(pending.values()))
        self.assertEqual(row["reason"],"discovery-ref-unavailable")
        row["retry_at"]="2000-01-01T00:00:00+00:00"
        research.save(ledger,pending)
        with patch.object(loop,"resolve_ref",return_value=B):
            result=loop.scan(self.root,self.root/"retry",self.cache,["scene-feed"],mode="discover",
                             discovery=lambda *_:([],[]),queue_path=ledger)
        changed=db.read_json(self.root/"retry"/"queue.json")
        merged=queue.merge(pending,changed)
        self.assertEqual({r["state"] for r in merged.values()},{"closed","queued"})
        self.assertEqual([r["revision"] for r in merged.values() if r["kind"]=="new-source"],[B])

    def test_public_document_conditional_probe(self):
        item={"lane":"haptics","source_id":"doc","project":"Public SDK doc","pinned":"v1",
              "url":"https://example.org/sdk","track":{"kind":"document"}}
        class Response:
            status=200
            headers={"ETag":'"v1"'}
            def __enter__(self): return self
            def __exit__(self,*_): pass
            def read(self,*_): return b"public document"
        first=loop.probe_document(item,lambda *_args,**_kwargs:Response())
        self.assertEqual(first["status"],"observed")
        self.assertEqual(first["event"]["state"],"closed")
        item["previous_probe"]=first["event"]["proof_refs"]
        def conditional(req,**_):
            self.assertEqual(req.get_header("If-none-match"),'"v1"')
            raise HTTPError(item["url"],304,"unchanged",{},None)
        self.assertEqual(loop.probe_document(item,conditional)["status"],"unchanged")
        class Changed(Response):
            headers={"ETag":'"v2"'}
            def read(self,*_): return b"new document"
        changed=loop.probe_document(item,lambda *_args,**_kwargs:Changed())
        self.assertEqual(changed["event"]["reason"],"public-document-change")
        self.assertEqual(changed["event"]["state"],"queued")
        self.assertNotIn("payload",changed["event"]["proof_refs"])

    def test_registered_source_dedup_is_lane_specific(self):
        row={"full_name":"Example/PublicResearch","id":123,"default_branch":"main",
             "license":{"spdx_id":"MIT"},"private":False}
        known={"lane":"scene-feed","source_id":"existing","project":row["full_name"],
               "track":{"kind":"branch","ref":"main"}}
        def api(path):
            if path.endswith("/readme"):return {"encoding":"base64","content":""}
            return {"items":[row]} if path.startswith("search/") else row
        with patch.object(loop,"resolve_ref",return_value=B):
            result,errors=loop.discover(loop.LANES,[known],github=api)
        self.assertFalse(errors)
        self.assertEqual([(r["lane"],r["source_id"]) for r in result],[("haptics","github:123")])

    def test_discovery_deduplicates_repo_identity_across_keywords(self):
        row={"full_name":"Example/PublicResearch","id":123,"default_branch":"main",
             "license":{"spdx_id":"MIT"},"private":False,"fork":True,
             "parent":{"id":122}}
        def api(path):
            return {"items":[row]} if path.startswith("search/") else row
        with patch.object(loop,"resolve_ref",return_value=B):
            result,errors=loop.discover(["scene-feed"],[],github=api)
        self.assertEqual(len(result),1);self.assertFalse(errors)
        self.assertEqual(result[0]["source_id"],"github:123")
        self.assertEqual(result[0]["parent_id"],122)
        self.assertGreater(len(result[0]["queries"]),1)
        source=result[0]
        event=loop.source_event(source,B,"new-source",[B,"MIT"],queries=["first"],references=[])
        q={}
        loop.enqueue(q,event)
        job=next(iter(q))
        queue.transition(q,job,"queued","running",{"reason":"actual task","task_id":"opaque-1"})
        proposal={}
        loop.enqueue(proposal,event|{"queries":["second"],"references":[{"project":"example/reference","blob":"a"*40}]})
        merged=queue.merge(q,proposal)
        self.assertEqual(merged[job]["queries"],["first","second"])
        self.assertEqual(merged[job]["task_id"],"opaque-1")
        self.assertEqual(merged[job]["state"],"running")

        # The very first receipt can contain multiple references in discovery
        # order. Replaying that exact artifact must not change the ledger.
        fresh={}
        loop.enqueue(fresh,event|{"queries":["second","first"],"references":[
            {"project":"example/z","blob":"b"*40},
            {"project":"example/a","blob":"a"*40}]})
        initial=queue.merge({},fresh)
        self.assertEqual(queue.merge(initial,fresh),initial)


if __name__=="__main__":
    unittest.main()
