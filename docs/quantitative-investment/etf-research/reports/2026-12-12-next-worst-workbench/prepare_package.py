"""Build the exact preview bundle from pinned Git objects and independent GitHub raw reads."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from time import sleep

PREFIX = "docs/quantitative-investment/etf-research/"
FOLDER = "reports/2026-12-12-next-cohort-worst/"
API = "/api/v1/research/etf-expansion/"
MANIFEST = FOLDER + "release-manifest.json"
GATE = "config/etf_expansion_next_worst_releases.json"
ACCEPTED = FOLDER + "public-readback.json"
ENTRY = "site/workbench/index.html"
VITE = "site/workbench/.vite/manifest.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return digest(json.dumps(value, ensure_ascii=False, separators=(",",":"), sort_keys=True).encode())


def source(commit, path):
    if not path or path.startswith("/") or ".." in PurePosixPath(path).parts or str(PurePosixPath(path)) != path:
        raise ValueError("Invalid release path")
    return subprocess.check_output(["git","cat-file","blob",commit+":"+PREFIX+path])


def remote(commit, path):
    request = Request("https://raw.githubusercontent.com/weiaijie/blog/" + commit + "/" + quote(PREFIX+path),
                      headers={"User-Agent":"ETF-research-readback"})
    for attempt in range(3):
        try:
            with urlopen(request,timeout=45) as reply:
                data=reply.read()
            if data != source(commit,path):
                raise ValueError("Public bytes differ from the selected Git object: "+path)
            return data
        except OSError:
            if attempt == 2:
                raise
            sleep(2 ** attempt)


def contract(files, nonbuild):
    entry, = json.loads(files[GATE])["releases"]
    published = entry["publishedAt"]
    clock = dict(asOf="2026-12-12",observedAt=published,through="2026-12-11")
    observed = datetime.fromisoformat(published)
    query = dict(asOf=clock["asOf"],observedAt=published)
    manifest = json.loads(files[MANIFEST])
    index = json.loads(files[FOLDER+"index.json"])
    checked = dict(publishedAt=published,verificationFinishedAt=manifest["verificationFinishedAt"])
    summary = dict(status="verified", windows=index["windows"],windowEndpoint=API+"next-worst-window",
                   indexPath=FOLDER+"index.json",selection="minimum_candidate_ending_pnl",**checked,**clock)
    probes=[]
    def probe(label, view, params, status, expected=None, absent=()):
        row=dict(label=label,path=API+view+"?"+urlencode(params),status=status)
        if expected is not None:
            row["jsonSha256"]=canonical(expected)
        if absent:
            row["absent"]=list(absent)
        probes.append(row)
    probe("summary","next-worst",query,200,summary)
    for label, changed in (("one-microsecond-before",dict(observedAt=(observed-timedelta(microseconds=1)).isoformat())),
                           ("day-before",dict(asOf="2026-12-11"))):
        params=dict(query,**changed)
        unavailable=dict(status="not_yet_available",publishedAt=None,through=clock["through"],**params)
        for view, selection in (("next-worst", {}),("next-worst-window",dict(case="gold",years=2))):
            probe(label+"-"+view,view,dict(params,**selection),200,unavailable,("windows","lines","orders","summary"))
    for case, periods in index["windows"].items():
        for years, item in periods.items():
            params=dict(query,case=case,years=years)
            common=dict(kind="worst",comparison=case,duration=int(years),**clock,**checked)
            expected=dict(common,status="insufficient_mature_windows")
            if item:
                replay=json.loads(files[item["worst"]["path"]])
                expected=dict(replay,**common,status="verified")
            probe(case+"-"+years,"next-worst-window",params,200,expected)
    for label,params in (("unknown-case",dict(case="bad",years=1)),("wrong-duration",dict(case="gold",years=3)),
                         ("extra-selector",dict(case="gold",years=2,kind="latest"))):
        probe(label,"next-worst-window",dict(query,**params),400,absent=("lines","orders","summary"))
    return dict(nonBuildFiles=sorted(nonbuild),probes=probes)


def write(path, obj):
    with path.open("x",encoding="utf8",newline="\n") as f:
        f.write(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", required=True)
    p.add_argument("--out",type=Path,required=True,help="a new directory")
    args=p.parse_args()
    commit=args.commit
    if not re.fullmatch(r"[a-f0-9]{40}",commit):
        raise ValueError("Expected a full commit hash")
    branch=subprocess.check_output(["git","ls-remote","https://github.com/weiaijie/blog","refs/heads/redesign-pc"],text=True).split()[0]
    subprocess.run(["git","merge-base","--is-ancestor",commit,branch],check=True)
    template=json.loads(source(commit,MANIFEST))
    nonbuild=set(template["files"]) | {GATE,MANIFEST,ACCEPTED,"scripts/etf_expansion_api.py","scripts/etf_expansion_next_worst.py"}
    entries=json.loads(source(commit,VITE))
    paths=set(nonbuild) | {ENTRY,VITE}
    for row in entries.values():
        paths.update("site/workbench/"+path for path in (row["file"],*row.get("css",[]),*row.get("assets",[])))
    names=sorted(paths)
    with ThreadPoolExecutor(max_workers=12) as pool:
        files=dict(zip(names,pool.map(lambda n:remote(commit,n),names),strict=True))
    for name,expected in template["files"].items():
        if digest(files[name]) != expected:raise ValueError("Study member differs: "+name)
    request_contract=contract(files,nonbuild)
    args.out.mkdir(parents=True,exist_ok=False)
    tar_path=args.out/"runtime.tar"
    with tarfile.open(tar_path,"x:") as tar:
        for name,body in files.items():
            info=tarfile.TarInfo(name)
            info.size=len(body)
            info.mode=0o644
            tar.addfile(info,BytesIO(body))
    changed=set(subprocess.check_output(["git","diff-tree","--no-commit-id","--name-only","-r",commit],text=True).splitlines())
    proof=dict(ref="refs/heads/redesign-pc",commit=commit,branchTipAtRead=branch,
               observedAt=datetime.now(timezone.utc).isoformat(),tarSha256=digest(tar_path.read_bytes()),
               runtimeFiles={n:digest(b) for n,b in files.items()},
               changedFileSha256={n:digest(b) for n,b in files.items() if PREFIX+n in changed})
    write(args.out/"github-readback.json",proof)
    write(args.out/"agent-contract.json",request_contract)
    print("Verified",len(files),"public runtime members and",len(request_contract["probes"]),"fixed probes.")


if __name__=="__main__":
    main()