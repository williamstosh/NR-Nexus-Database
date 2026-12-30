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


if __name__=="__main__":
    unittest.main()
