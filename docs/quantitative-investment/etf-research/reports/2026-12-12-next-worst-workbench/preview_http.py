"""Run a loopback-only, temporary browser rehearsal with the production request handler."""
import argparse
from http.server import ThreadingHTTPServer
import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

import stage_release as release


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle",type=Path,required=True)
    p.add_argument("--commit",required=True)
    p.add_argument("--listen-record",type=Path,required=True)
    args=p.parse_args()
    contract=json.loads((args.bundle/"agent-contract.json").read_bytes())
    files,_,proof=release.read_approved(args.bundle/"runtime.tar",args.bundle/"github-readback.json",args.commit,contract)
    with TemporaryDirectory(prefix="next-worst-http-") as folder:
        assets=release.local_stage(files,Path(folder))
        staged=Path(folder)/"stage"
        tested=release.isolated_checks(contract,staged)
        server=importlib.import_module("serve_market")
        if server.ROOT != release.ROOT:
            raise ValueError("Expected the original read-only HTTP handler")
        server.ROOT,server.SITE=staged,staged/"site"
        server.ASSETS=assets
        candidate=set(release.NEW_ROUTES)
        class Preview(server.Handler):
            def reply(self,send_body):
                request=urlsplit(self.path)
                if request.scheme or request.netloc or not request.path.startswith("/") or request.path.startswith("//"):
                    self.send_error(400);return
                if request.path in candidate or request.path in assets:
                    # Serve new research and the complete build via the actual handler.
                    return super().reply(send_body)
                if not (request.path.startswith("/api/") or request.path in ("/market-data.json","/stock-research.json","/strategy-catalog.json")):
                    self.send_error(404);return
                try:
                    upstream=urlopen(release.BASE+self.path,timeout=180)
                except HTTPError as error:
                    upstream=error
                with upstream:
                    body=upstream.read()
                    self.send_response(upstream.status)
                    self.send_header("Content-Type",upstream.headers.get("Content-Type","application/json"))
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(body)))
                    self.end_headers()
                    if send_body:self.wfile.write(body)
        with ThreadingHTTPServer(("127.0.0.1",0),Preview) as http:
            ready=dict(commit=args.commit,pid=__import__("os").getpid(),port=http.server_address[1],
                       observedAt=release.utc_now().isoformat(),sourceRuntimeTarSha256=proof["tarSha256"],
                       assetRoutes=len(assets),verifiedOfflineProbes=len(tested))
            with args.listen_record.open("x",encoding="utf8") as file:
                json.dump(ready,file,indent=2);file.write("\n")
            http.serve_forever()


if __name__=="__main__":
    main()