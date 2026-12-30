"""Verify a reviewed local data snapshot or read back its approved public bytes."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from urllib import request

import catalog as db
import research


def run_tool(root, script, args):
    import sys
    subprocess.run([sys.executable,"-B",str(root/"tools"/script),*map(str,args)],
                   cwd=root,check=True)


def verify(root, lane, previous, output):
    """Use existing validators. Nothing is published or rewritten here."""
    output.mkdir(parents=True,exist_ok=True)
    if lane=="scene-feed":
        run_tool(root,"upstream.py",["verify","--root",root])
        run_tool(root,"project_research.py",["--root",root,"--check"])
        path=root/"dist/scene-feed.json"
        args=["--root",root,"--check"]
        if previous:
            args+=["--previous",previous]
        run_tool(root,"build.py",args)
        run_tool(root,"wiki.py",["--root",root,"--out",output/"Game-Compatibility.md"])
    else:
        path=root/"dist/haptics-profiles.json"
        args=["--root",root,"--check"]
        if previous:
            args+=["--previous",previous]
        run_tool(root,"haptics.py",args)
    payload=db.read_bytes(path)
    snapshot=db.parse(payload)
    # A git archive under the repository's tmp directory is not that
    # repository's current checkout; don't mislabel its results with parent HEAD.
    top=subprocess.run(["git","-C",str(root),"rev-parse","--show-toplevel"],capture_output=True,text=True)
    source_head=None
    if top.returncode==0 and Path(top.stdout.strip()).resolve()==root.resolve():
        source_head=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    return {"lane":lane,"data_version":snapshot["data_version"],"sha256":hashlib.sha256(payload).hexdigest(),
            "bytes":len(payload),"changed":previous is None or payload!=db.read_bytes(previous),
            "source_head":source_head,"source_kind":"checkout" if source_head else "isolated-snapshot"}


def readback(repo,ref,lane,receipt):
    db.require(research.revision(ref) or ref=="main","use reviewed commit or current public main")
    db.require(repo=="williamstosh/NR-Nexus-Database","unexpected publication repository")
    asset="scene-feed.json" if lane=="scene-feed" else "haptics-profiles.json"
    url=f"https://raw.githubusercontent.com/{repo}/{ref}/dist/{asset}"
    with request.urlopen(url,timeout=30) as response:
        payload=response.read(db.LIMIT+1)
        db.require(response.status==200 and len(payload)<=db.LIMIT,"invalid public asset response")
    actual=db.parse(payload)
    sha=hashlib.sha256(payload).hexdigest()
    db.require(receipt["lane"]==lane and receipt["sha256"]==sha and receipt["data_version"]==actual["data_version"],
               "published bytes/version differ from reviewed data")
    return {"url":url,"sha256":sha,"data_version":actual["data_version"],"bytes":len(payload)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=db.ROOT)
    p.add_argument("--lane",choices=("scene-feed","haptics"),required=True)
    p.add_argument("--out",type=Path,required=True)
    sub=p.add_subparsers(dest="action",required=True)
    v=sub.add_parser("verify");v.add_argument("--previous",type=Path)
    r=sub.add_parser("readback");r.add_argument("--receipt",type=Path,required=True);r.add_argument("--ref",default="main")
    a=p.parse_args()
    out=a.out.resolve()
    db.require(not any(out.is_relative_to(a.root.resolve()/f) for f in ("sources","data","dist")),
               "use a real staging/receipt directory")
    if a.action=="verify":
        result=verify(a.root,a.lane,a.previous,out)
    else:
        result=readback("williamstosh/NR-Nexus-Database",a.ref,a.lane,db.read_json(a.receipt))
    research.save(out/(a.action+".json"),result)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()
