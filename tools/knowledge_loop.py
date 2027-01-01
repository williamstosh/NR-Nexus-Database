"""Track public source identities and stage incremental research, with no data publication."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
import importlib
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib import request, error, parse

import catalog as db
import community_sources as sources
import research


LANES = ("scene-feed", "haptics")
QUEUE = "sources/knowledge-queue.json"
SETTINGS = "sources/knowledge-tracking.json"
QUERIES = {
    "scene-feed": [
        'DLSS ReShade addon', 'DLAA TAA upscaler', 'FSR XeSS frame generation mod',
        '"motion vectors" ReShade', '"depth buffer" game shader', '"camera jitter" game rendering',
        'HUDless frame generation', 'Unity Unreal upscaler mod', 'Vulkan OpenGL upscaler game',
        'DLSS injection mod', 'DLSS DLAA injection', 'DLAA injector', 'FSR injector', 'XeSS injection'
    ],
    "haptics": [
        'DualSense adaptive triggers game mod', 'DualSense haptics PCM',
        'DualSense Bluetooth HID rumble', 'GameInput controller force feedback',
        'Steam Input native passthrough', 'game telemetry haptics UDP', 'REFramework DualSense',
        'Unity Unreal haptic feedback game controller', 'DualShock XInput controller mapping'
    ],
}
ACTIVE = {"queued", "running", "ready-review", "waiting-pc", "waiting-authority",
          "accepted", "rejected", "blocked", "retry", "closed"}
REPO = re.compile(r"[\w.-]+/[\w.-]+", re.ASCII)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def load(path, default):
    return db.read_json(path) if path.is_file() else default


def save(path, value):
    research.save(path, value)


def api(path):
    """Read only GitHub public metadata. Never fetch URLs supplied by search content."""
    url = "https://api.github.com/" + path.lstrip("/")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "NR-Nexus-knowledge-loop",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token := os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    # GitHub can redirect a renamed repository to its canonical identity.
    # Keep authorization on the API host; never follow an external redirect.
    class ApiRedirect(request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, hdrs, newurl):
            parts=parse.urlsplit(newurl)
            if parts.scheme!="https" or parts.hostname!="api.github.com":
                return None
            return super().redirect_request(req,fp,code,msg,hdrs,newurl)
    with request.build_opener(ApiRedirect).open(request.Request(url, headers=headers), timeout=25) as response:
        return db.parse(response.read(db.LIMIT + 1))


def identity(row):
    repo = row["full_name"]
    db.require(REPO.fullmatch(repo) and all(p not in (".", "..") for p in repo.split("/"))
               and type(row["id"]) is int and row["id"] > 0 and not row.get("private"),
               "invalid public GitHub repository")
    branch = row["default_branch"]
    db.require(isinstance(branch, str) and re.fullmatch(r"[\w./-]+", branch) and ".." not in branch,
               "invalid public branch")
    license = row.get("license") or {}
    parent = row.get("parent") or {}
    return {"source_id": f"github:{row['id']}", "project": repo, "branch": branch,
            "license_hint": license.get("spdx_id") or "unknown",
            "fork": bool(row.get("fork")), "parent_id": parent.get("id")}


def resolve_ref(project, tracking, github=api):
    kind, ref = tracking["kind"], tracking.get("ref")
    if kind == "branch":
        return sources.head(project, ref)
    if kind == "release":
        row = github(f"repos/{project}/releases/latest")
        ref = row["tag_name"]
    db.require(kind in ("release", "tag") and isinstance(ref, str) and ref
               and re.fullmatch(r"[\w./-]+", ref) and ".." not in ref, "invalid tracked ref")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    target = "refs/tags/" + ref
    result = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", "--exit-code",
                             f"https://github.com/{project}.git", target, target+"^{}"],
                            capture_output=True, text=True, timeout=45, check=True, env=env)
    refs = {line.split("\t")[1]: line.split("\t")[0] for line in result.stdout.splitlines()}
    sha = refs.get(target+"^{}", refs.get(target))
    db.require(research.revision(sha), "invalid tag revision")
    return sha


def registered(root, lanes, selected=None):
    settings = load(root / SETTINGS, {})
    scene = db.read_json(root / "sources/community-projects.json")
    pins = db.read_json(root / "sources/community-revisions.json")
    db.require(scene.keys() == pins.keys(), "Scene Feed source lock mismatch")
    items = []
    if "scene-feed" in lanes:
        for project, branch in scene.items():
            raw = research.target(root / research.DIRECTORY, project)
            tracker = settings.get("scene-feed", {}).get(project, {"kind": "branch", "ref": branch})
            items.append(dict(lane="scene-feed", source_id=project.casefold(), project=project,
                              pinned=pins[project], track=tracker, raw=raw))
        # Reference-only sources have a reviewed public identity and ref, but
        # no source extraction or formal Raw. Keep them independently tracked
        # without weakening the project/revision/Raw atomicity requirement.
        formal = {name.casefold() for name in scene}
        for project, row in sorted(settings.get("scene-feed-references", {}).items()):
            meta = row["source_identity"]
            db.require(REPO.fullmatch(project) and project == meta["project"]
                       and project.casefold() not in formal
                       and re.fullmatch(r"github:[1-9][0-9]*", meta["source_id"])
                       and research.revision(row["pinned"]), "invalid reference-only source identity")
            items.append(dict(lane="scene-feed", source_id=meta["source_id"], project=project,
                              pinned=row["pinned"], track={"kind":"branch","ref":meta["branch"]},
                              reference_only=True, source_identity=meta))
    if "haptics" in lanes and (root / "sources/haptics/upstream.json").is_file():
        # Actual reviewed Haptics source pins: no invented reader or schema.
        lock = db.read_json(root / "sources/haptics/upstream.json")
        for sid, pin in lock["sources"].items():
            raw = root / "sources/haptics/raw" / (sid + ".json")
            row = db.read_json(raw)
            project = row["project"]
            tracker = settings.get("haptics", {}).get(sid)
            if not tracker:
                tracker = {"kind":"default"}
            items.append(dict(lane="haptics", source_id=sid, project=project,
                              pinned=pin["commit"], track=tracker, raw=raw))
        # Public Raw from an earlier manual investigation can be tracked even
        # when it has no reviewed executable reader. Those changes request research.
        for raw in sorted((root/"sources/haptics/raw").glob("*.json")):
            row=db.read_json(raw)
            sid=row.get("source_id")
            project=row.get("project")
            if sid in lock["sources"] or row.get("kind") in ("community","community-preference","measurement"):
                continue
            url=row.get("url")
            if not isinstance(url,str):
                continue
            parts=parse.urlsplit(url)
            if parts.scheme!="https" or not parts.hostname or parts.username or parts.password:
                continue
            if REPO.fullmatch(project or "") and research.revision(row.get("revision")) and (url==f"https://github.com/{project}" or url.startswith(f"https://github.com/{project}/blob/")):
                tracker=settings.get("haptics",{}).get(sid,{"kind":"default"})
                items.append(dict(lane="haptics",source_id=sid,project=project,pinned=row["revision"],
                                  track=tracker,raw=raw,manual=True))
            else:
                # Already-recorded public specification / reference, not user
                # contribution or measurement; do not save its page contents.
                items.append(dict(lane="haptics",source_id=sid,project=project,pinned=row["revision"],
                                  track={"kind":"document"},raw=raw,url=parts._replace(fragment="").geturl(),manual=True))
    return [item for item in items if not selected or item["source_id"] in selected or item["project"] in selected]


def key(event):
    return db.digest({k:event[k] for k in ("lane", "source_id", "kind", "semantic_digest")})


def merge_source_links(prior,event):
    if prior.get("kind")!="new-source" or event.get("kind")!="new-source":
        return prior
    queries=sorted(set(prior.get("queries",[]))|set(event.get("queries",[])))
    refs={db.digest(ref):ref for ref in prior.get("references",[])+event.get("references",[])}
    return prior|{"queries":queries,"references":[refs[k] for k in sorted(refs)]}


def enqueue(queue, event):
    job_key = key(event)
    if job_key in queue:
        # Never overwrite task ownership or review decisions during scan.
        queue[job_key]=merge_source_links(queue[job_key],event)
        return False
    queue[job_key] = dict(event, job_key=job_key, state=event.get("state","queued"),
                          observed=now(), task_id=None)
    return True


def safe_failure(exc):
    # Public artifacts never include stderr, request headers, or arbitrary input text.
    if isinstance(exc, error.HTTPError):
        retry = exc.headers.get("Retry-After") or exc.headers.get("X-RateLimit-Reset")
        return {"type": f"HTTP-{exc.code}", "retry_after": retry if retry and retry.isdecimal() else None}
    if isinstance(exc, subprocess.TimeoutExpired):
        return {"type":"timeout"}
    if isinstance(exc, subprocess.CalledProcessError):
        return {"type":"remote-ref-unavailable"}
    if isinstance(exc, db.Invalid):
        return {"type":"invalid-input-or-review-needed"}
    return {"type":type(exc).__name__}


def source_event(item, sha, kind, semantic, **fields):
    return dict(lane=item["lane"], source_id=item["source_id"], project=item["project"],
                pinned=item.get("pinned"), revision=sha, kind=kind, semantic_digest=db.digest(semantic), **fields)


def probe_document(item, opener=None):
    """Conditional public document read, recording content identity only."""
    previous=item.get("previous_probe") or {}
    headers={"User-Agent":"NR-Nexus-knowledge-loop"}
    if previous.get("etag"):
        headers["If-None-Match"]=previous["etag"]
    if previous.get("last_modified"):
        headers["If-Modified-Since"]=previous["last_modified"]
    if opener is None:
        class HttpsOnly(request.HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,hdrs,newurl):
                if parse.urlsplit(newurl).scheme!="https":
                    return None
                return super().redirect_request(req,fp,code,msg,hdrs,newurl)
        opener=request.build_opener(HttpsOnly()).open
    try:
        with opener(request.Request(item["url"],headers=headers),timeout=30) as response:
            payload=response.read(db.LIMIT+1)
            db.require(response.status==200 and 0<len(payload)<=db.LIMIT,"invalid public document response")
            identity=hashlib.sha256(payload).hexdigest()
            def header(name):
                value=response.headers.get(name)
                return value if value and len(value)<=256 and not re.search(r"[\x00-\x1f\x7f]",value) else None
            proof={"content_sha256":identity,"etag":header("ETag"),"last_modified":header("Last-Modified")}
    except error.HTTPError as exc:
        if exc.code==304 and previous:
            return {"status":"unchanged","revision":previous["content_sha256"]}
        raise
    if previous.get("content_sha256")==identity:
        return {"status":"unchanged","revision":identity}
    event=source_event(item,identity,"document-probe",[item["url"],identity],
                       reason="public-document-change" if previous else "public-document-baseline",
                       state="queued" if previous else "closed",
                       document_url=item["url"],proof_refs=proof)
    return {"status":"changed" if previous else "observed","revision":identity,"event":event}


def track_one(item, root, cache, out, *, resolve=resolve_ref, github=api):
    project = item["project"]
    track = item["track"]
    if track["kind"]=="document":
        return probe_document(item)
    db.require(REPO.fullmatch(project), "invalid source project")
    if track["kind"] == "default":
        meta = identity(github(f"repos/{project}"))
        track = {"kind":"branch", "ref":meta["branch"]}
    sha = resolve(project, track)
    if item.get("reference_only"):
        if sha == item["pinned"]:
            return {"status":"unchanged","revision":sha}
        event = source_event(item,sha,"changed",[sha],reason="reference-revision-review",
                             source_identity=item["source_identity"],
                             proof_refs={"compare":f"https://github.com/{project}/compare/{item['pinned']}...{sha}",
                                         "previous_reviewed_revision":item["pinned"]})
        return {"status":"changed","revision":sha,"event":event}
    raw = db.read_json(item["raw"])
    if item["lane"] == "scene-feed":
        research.check(raw, project, item["pinned"])
        try:
            extractor = importlib.import_module(research.adapter(project))
        except (db.Invalid, ImportError):
            if sha==item["pinned"]:
                return {"status":"unchanged","revision":sha}
            return {"status":"changed","revision":sha,"event":source_event(
                item,sha,"new-reader",[sha,db.digest(raw)],reason="no-compatible-extractor",
                proof_refs={"prior_raw_digest":db.digest(raw)})}
        # If extractor VERSION changes, replay from the pinned snapshot rather than relabel old jobs.
        replay = raw["extractor"] != extractor.__name__ or any(
            job["version"] != extractor.VERSION for job in raw["jobs"].values())
        if sha == item["pinned"] and not replay:
            return {"status":"unchanged", "revision":sha}
        sources.fetch(cache, project, sha)
        stage = out / item["lane"] / db.digest([project,sha,extractor.VERSION])
        stage.mkdir(parents=True, exist_ok=True)
        # Existing extractor computes exact dependencies and reuses unaffected jobs.
        # Generate a private review candidate even on license changes; don't expose it via public artifact.
        with sources.Source(cache, project) as src:
            db.require(src.commit == sha, "snapshot revision mismatch")
            candidate = research.scan(src, extractor, raw)
        delta = research.diff(raw,candidate)
        reader_update=replay and sha==item["pinned"]
        semantic=[sha,extractor.VERSION,delta]+([extractor.__name__] if reader_update else [])
        event = source_event(item,sha,"reader-updated" if reader_update else "changed",
                             semantic, affected=delta["added"]+delta["changed"]+delta["retired"],
                             reason="license-review" if delta["license_changes"] else "source-review",
                             state="queued" if delta["license_changes"] else "ready-review",
                             proof_refs={"raw_digest":db.digest(candidate),"delta_digest":db.digest(delta),
                                         "reader":extractor.__name__})
        if not delta["license_changes"]:
            # Only staged reviewed-format facts; public publication still requires actual review.
            review=stage/"candidate.json"
            save(review,candidate)
            save(stage/"delta.json",delta)
            event["staging_ref"]=review.relative_to(out).as_posix()
        return {"status":"changed","revision":sha,"fetched":True,"event":event}
    if item.get("manual"):
        if sha==item["pinned"]:
            return {"status":"unchanged","revision":sha}
        event=source_event(item,sha,"changed",[sha,db.digest(raw)],reason="haptics-new-reader",
                           proof_refs={"prior_raw_digest":db.digest(raw)})
        return {"status":"changed","revision":sha,"event":event}
    # Stable Haptics adapter has independent proof and staging contract.
    import haptics_upstream as hp
    # The pinned reader determines whether unchanged is truly unchanged; its refresh
    # already avoids downloads if ref + dependencies + reader version are equal.
    if track["kind"] == "branch":
        result=hp.refresh(root,item["source_id"],latest=track["ref"])
    else:
        result=hp.refresh(root,item["source_id"],fetch=True,commit=sha)
    report=result["report"]
    if report["status"]=="unchanged":
        return {"status":"unchanged","revision":report["commit"]}
    event=source_event(item,report["commit"],"changed",report,
                       reason="haptics-review" if report["status"]=="review" else "haptics-reader-or-license-review",
                       state="ready-review" if report["status"]=="review" else "queued",
                       proof_refs={"report_digest":db.digest(report)})
    if report["status"]=="review":
        stage=out/item["lane"]/db.digest([item["source_id"],report["commit"],db.digest(report)])
        if not stage.exists():
            hp.stage(root,stage,result)
        event["staging_ref"]=stage.relative_to(out).as_posix()
    return {"status":"changed","revision":report["commit"],"event":event}


def discover(lanes, existing, github=api, pages=1):
    """Keywords are leads, never licensing evidence or automatically registered Raw."""
    github=lru_cache(maxsize=None)(github)
    known={lane:{item["project"].casefold() for item in existing if item["lane"]==lane} for lane in LANES}
    candidates={}
    failures=[]
    known_ids={lane:set() for lane in LANES}
    def registered_identity(project):
        try:
            return identity(github("repos/"+project))["source_id"]
        except (OSError,ValueError,KeyError):
            return None
    names=sorted({x["project"] for x in existing if x["track"]["kind"]!="document"})
    with ThreadPoolExecutor(max_workers=4) as pool:
        identities=dict(zip(names,pool.map(registered_identity,names),strict=True))
    for item in existing:
        if identity_value:=identities.get(item["project"]):
            known_ids[item["lane"]].add(identity_value)
    if names:
        print(f"Discovery: resolved {sum(v is not None for v in identities.values())}/{len(names)} registered identities",flush=True)
    for lane in lanes:
        for query in QUERIES[lane]:
            for page in range(1,pages+1):
                try:
                    result=github("search/repositories?"+parse.urlencode({
                        "q":query+" is:public","per_page":30,"page":page}))
                    for row in result["items"]:
                        meta=identity(row)
                        if meta["project"].casefold() in known[lane] or meta["source_id"] in known_ids[lane]:
                            continue
                        item=candidates.setdefault((lane,meta["source_id"]),meta | {"lane":lane,"queries":[]})
                        if query not in item["queries"]:
                            item["queries"].append(query)
                    print(f"Discovery: {lane} query {query!r}, page {page}: {len(result['items'])} results",flush=True)
                    if len(result["items"])<30:
                        break
                except (OSError,ValueError,KeyError) as exc:
                    failures.append({"lane":lane,"query":query,"page":page,**safe_failure(exc)})
                    break
    def links_for(registered):
        found=[]
        errors=[]
        try:
            doc=github("repos/"+registered["project"]+"/readme")
            if doc.get("encoding")!="base64":
                return found,errors
            markdown=base64.b64decode(doc["content"]).decode("utf-8","replace")
            refs=sorted(set(re.findall(r"https://github\.com/([\w.-]+/[\w.-]+)",markdown,re.ASCII)))
            for ref in refs:
                ref=ref.removesuffix(".git")
                if ref.casefold() in known[registered["lane"]] or not REPO.fullmatch(ref):
                    continue
                try:
                    meta=identity(github("repos/"+ref))
                except (OSError,ValueError,KeyError):
                    continue
                if meta["source_id"] not in known_ids[registered["lane"]]:
                    found.append((meta,{"project":registered["project"],"blob":doc.get("sha")}))
        except (OSError,ValueError,KeyError) as exc:
            errors.append({"lane":registered["lane"],"source_id":registered["source_id"],**safe_failure(exc)})
        return found,errors
    linked=[r for r in existing if r["lane"] in lanes and r["track"]["kind"]!="document"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,(found,errors) in enumerate(pool.map(links_for,linked),1):
            registered=linked[i-1]
            failures.extend(errors)
            for meta,citation in found:
                item=candidates.setdefault((registered["lane"],meta["source_id"]),meta|{"lane":registered["lane"],"queries":[]})
                item.setdefault("references",[])
                if citation not in item["references"]:
                    item["references"].append(citation)
            if i==len(linked) or i%10==0:
                print(f"Discovery: reviewed {i}/{len(linked)} public README references",flush=True)
    def resolve_candidate(item):
        # Resolve actual fork identity and immutable branch revision. A useful
        # changed fork remains a candidate rather than blanket exclusion.
        try:
            meta=identity(github("repos/"+item["project"]))
            item.update(meta)
            item["revision"]=resolve_ref(item["project"],{"kind":"branch","ref":item["branch"]},github)
            return None
        except (OSError,ValueError,subprocess.SubprocessError,KeyError) as exc:
            return {"lane":item["lane"],"source_id":item["source_id"],**safe_failure(exc)}
    candidate_rows=list(candidates.values())
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,failure in enumerate(pool.map(resolve_candidate,candidate_rows),1):
            if failure:
                failures.append(failure)
            if i==len(candidate_rows) or i%10==0:
                print(f"Discovery: resolved {i}/{len(candidate_rows)} candidate refs",flush=True)
    return list(candidates.values()), failures


def scan(root, out, cache, lanes=LANES, *, mode="track", jobs=4, queue_path=None,
         tracker=track_one, discovery=discover, selected=None):
    queue_path=queue_path or root/QUEUE
    original_queue=load(queue_path,{})
    queue=original_queue.copy()
    db.require(isinstance(queue,dict) and all(k==v.get("job_key") and v.get("state") in ACTIVE
               for k,v in queue.items()),"invalid queue ledger")
    items=registered(root,lanes,selected)
    for item in items:
        if item["track"]["kind"]=="document":
            prior=sorted((x for x in queue.values() if x.get("kind")=="document-probe"
                          and x["source_id"]==item["source_id"] and x.get("document_url")==item["url"]),
                         key=lambda x:x["observed"])
            if prior:
                item["previous_probe"]=prior[-1]["proof_refs"]
    results=[]
    new_jobs=0
    out.mkdir(parents=True,exist_ok=True)
    def process(item):
        deferred=next((x for x in queue.values() if x.get("kind")=="source-retry"
                       and x["lane"]==item["lane"] and x["source_id"]==item["source_id"]
                       and x["state"]=="retry" and x.get("retry_at","")>now()),None)
        if deferred:
            return {"lane":item["lane"],"source_id":item["source_id"],"project":item["project"],"status":"deferred"}
        try:
            return dict(tracker(item,root,cache,out),lane=item["lane"],source_id=item["source_id"],
                        project=item["project"])
        except (OSError,ValueError,KeyError,subprocess.SubprocessError,ImportError) as exc:
            failure=safe_failure(exc)
            return {"lane":item["lane"],"source_id":item["source_id"],"project":item["project"],
                    "status":"retry","failure":failure}
    def checkpoint():
        changes={}
        for k,v in queue.items():
            if v==original_queue.get(k):
                continue
            if k in original_queue and v["kind"]=="new-source":
                # Existing coordinator receipt/owner is private; publish only
                # public source metadata and newly discovered provenance.
                v={name:v[name] for name in ("job_key","lane","source_id","project","pinned","revision",
                   "kind","semantic_digest","reason","source_identity","queries","references","observed") if name in v}
                v.update(state="queued",task_id=None)
            elif k in original_queue and v["kind"]=="source-retry":
                v={name:v[name] for name in ("job_key","lane","source_id","project","pinned","revision",
                   "kind","semantic_digest","reason","source_identity","queries","references","observed","retry_at","state") if name in v}
                v["task_id"]=None
            changes[k]=v
        save(out/"queue.json",changes)
    def process_result(item,result):
        nonlocal new_jobs
        if result["status"]=="retry":
            failure=result["failure"]
            delay=12*3600
            header=failure.get("retry_after")
            if header and header.isdecimal():
                seconds=int(header)
                delay=max(0,seconds-int(datetime.now(timezone.utc).timestamp())) if seconds>10**8 else seconds
            event=source_event(item,item["pinned"],"source-retry",[item["pinned"],failure["type"]],
                               reason=failure["type"],state="retry")
            event["retry_at"]=(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat(timespec="microseconds")
            retry_key=key(event)
            prior=queue.get(retry_key)
            if prior:
                if not prior.get("task_id") and prior["state"] in ("retry","closed"):
                    queue[retry_key]=prior|{"retry_at":event["retry_at"],"observed":now(),"state":"retry"}
            else:
                new_jobs+=enqueue(queue,event)
        elif result["status"] in ("unchanged","changed","observed"):
            for retry_key,prior in list(queue.items()):
                if prior.get("kind")=="source-retry" and prior["lane"]==item["lane"] and prior["source_id"]==item["source_id"] and prior["state"]=="retry" and not prior.get("task_id"):
                    queue[retry_key]=prior|{"state":"closed","observed":now(),"reason":"source probe recovered"}
        if result.get("event"):
            new_jobs+=enqueue(queue,result["event"])
        checkpoint()
    if mode in ("track","both"):
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            tasks={pool.submit(process,item):item for item in items}
            for task in as_completed(tasks):
                result=task.result()
                results.append(result)
                process_result(tasks[task],result)
        order={(i["lane"],i["source_id"]):n for n,i in enumerate(items)}
        results.sort(key=lambda r:order[(r["lane"],r["source_id"])])
    failures=[]
    if mode in ("discover","both"):
        candidates,failures=discovery(lanes,items)
        for item in candidates:
            if not research.revision(item.get("revision")):
                # Do not silently discard a discovered source because its ref
                # was unavailable during this run. The same canonical ID/ref
                # can be retried even if later keyword search order changes.
                pending=source_event(item,None,"source-retry",[item["source_id"],item["branch"]],
                    reason="discovery-ref-unavailable",state="retry",
                    source_identity={k:item[k] for k in ("source_id","project","branch","license_hint","fork","parent_id")},
                    queries=item["queries"],references=item.get("references",[]))
                pending["retry_at"]=(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat(timespec="microseconds")
                new_jobs+=enqueue(queue,pending)
                checkpoint()
                continue
            event=source_event(item,item["revision"],"new-source",
                               [item["revision"],item["license_hint"]],reason="discover-source-research",
                               source_identity={k:item[k] for k in ("source_id","project","branch","license_hint","fork","parent_id")},
                               queries=item["queries"],references=item.get("references",[]))
            new_jobs+=enqueue(queue,event)
            checkpoint()
        # Retry unresolved discovery identities no longer returned by search.
        for k,prior in list(queue.items()):
            if prior.get("kind")!="source-retry" or prior.get("reason")!="discovery-ref-unavailable" or prior["state"]!="retry" or prior["lane"] not in lanes or prior.get("task_id"):
                continue
            recovered=next((c for c in candidates if c["source_id"]==prior["source_id"] and c["lane"]==prior["lane"] and research.revision(c.get("revision"))),None)
            if recovered is None and prior.get("retry_at","")<=now():
                try:
                    recovered=prior["source_identity"]|{"lane":prior["lane"],"queries":prior["queries"],
                        "references":prior.get("references",[])}
                    recovered["revision"]=resolve_ref(recovered["project"],{"kind":"branch","ref":recovered["branch"]})
                except (OSError,ValueError,subprocess.SubprocessError) as exc:
                    failures.append({"lane":prior["lane"],"source_id":prior["source_id"],**safe_failure(exc)})
                    queue[k]=prior|{"retry_at":(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat(timespec="microseconds"),"observed":now()}
                    checkpoint()
                    continue
            if recovered:
                event=source_event(recovered,recovered["revision"],"new-source",
                    [recovered["revision"],recovered["license_hint"]],reason="discover-source-research",
                    source_identity={name:recovered[name] for name in ("source_id","project","branch","license_hint","fork","parent_id")},
                    queries=recovered["queries"],references=recovered.get("references",[]))
                new_jobs+=enqueue(queue,event)
                queue[k]=prior|{"state":"closed","observed":now(),"reason":"discovery ref recovered"}
                checkpoint()
    # Durable queue is a proposal, never writes main. The coordinator adopts the
    # semantic delta after checking the exact current ledger/base.
    # Upload only new or updated public source-health proposals. Never echo
    # a coordinator-owned receipt or task identifier into public artifacts.
    checkpoint()
    report={"observed":now(),"mode":mode,"lanes":list(lanes),"registered":len(items),
            "new_jobs":new_jobs,"unchanged":sum(r["status"]=="unchanged" for r in results),
            "changed":sum(r["status"]=="changed" for r in results),
            "document_baselines":sum(r["status"]=="observed" for r in results),
            "retry":sum(r["status"]=="retry" for r in results)+len(failures),
            "results":results,"discovery_failures":failures}
    save(out/"summary.json",report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=db.ROOT)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--mode",choices=["track","discover","both"],default="track")
    p.add_argument("--lane",choices=LANES,action="append")
    p.add_argument("--queue",type=Path)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--source",action="append",help="limit tracking to explicitly registered source(s)")
    args=p.parse_args()
    root=args.root.resolve()
    for path in (args.out.resolve(),args.cache.resolve()):
        db.require(not any(path.is_relative_to(root/f) for f in ("sources","data","dist")),"use a staging directory")
    db.require(args.out.resolve()!=args.cache.resolve(),"cache and public staging must be separate")
    report=scan(root,args.out.resolve(),args.cache.resolve(),args.lane or LANES,
                mode=args.mode,jobs=args.jobs,queue_path=args.queue,selected=args.source)
    print(json.dumps({k:v for k,v in report.items() if k not in ("results","discovery_failures")},sort_keys=True))


if __name__=="__main__":
    main()
