"""Verify the four-candidate post-registration catalog and contemporaneous positive control."""

import argparse
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
CANDIDATES = {"510500", "512100", "510880", "511160"}
CONTROL = "513500"
CANDIDATE_SHA = "0d56d550c84c99d8787d2520ea8f898a631d935315bd47fa575624526a284afb"
CONTROL_SHA = "916778c7c63bf266f13d23fbce973f4a646de79a06465c37d0c01d4c4a3676ce"
PREPARATION = "reports/2026-12-12-expansion-first-paired-receipt/preparation.json"
PREPARATION_SHA = "340e0325c8d3842e21538bfdb1a1f977163de2376e8e00525a7d01a04709268a"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def archived_registration(project, day, observed):
    from etf_expansion_status import phase_summary, read_attempts
    from etf_research.evidence_archive import safe_path
    from etf_research.policy_events import instant
    from etf_research.publication import read, sha
    from verify_etf_expansion_close import verify_registration

    preparation_path = safe_path(project, PREPARATION)
    require(sha(preparation_path) == PREPARATION_SHA, "The original paired preparation differs")
    preparation = read(preparation_path)
    cutoff = instant(preparation["asOf"])
    state = preparation["phases"]["register"]
    require(preparation["status"] == "prepared" and preparation["day"] == str(day)
            and preparation["completeScheduledPair"] is True
            and state["state"] == "captured" and instant(state["readyAt"]) <= cutoff <= observed,
            "The original scheduled registration was unavailable at the capture cutoff")
    for as_of in (cutoff, observed):
        attempts = read_attempts(project, as_of, target_day=day).get(day, [])
        require(phase_summary(day, "register", attempts, as_of) == state,
                "The original registration is not the selected scheduled receipt")
    relative = "data/snapshots/" + state["receipt"]
    proof = verify_registration(project, safe_path(project, relative), require_scheduled=True)
    digest = proof["receiptManifestSha256"]
    require(proof == preparation["comparisons"]["register"] and proof["day"] == str(day)
            and proof["scheduled"] is True and proof["readyAt"] == state["readyAt"]
            and proof["registrationChecks"]["registrationVersion"] == 2
            and preparation["fileSha256"][relative + "/manifest.json"] == digest,
            "The registration scope or original archived manifest differs")
    return {"receipt": state["receipt"], "readyAt": proof["readyAt"], "manifestSha256": digest}


def verify_report(project):
    from collect_etf_expansion import close_jobs, fund_universe, response_body, successful
    from etf_expansion_close_notices import catalog_check
    from etf_research.policy_events import instant
    from etf_research.publication import read, sha, verify_bundle
    from verify_dec11_replay_inputs import CLOSE, CLOSE_SHA
    from verify_etf_v9_announcement_refresh import DAY, THROUGH

    candidate, control = RAW / "candidates", RAW / "positive"
    for path, digest in ((candidate, CANDIDATE_SHA), (control, CONTROL_SHA), (CLOSE, CLOSE_SHA)):
        require(sha(path / "manifest.json") == digest, f"Source manifest differs: {path.name}")
        verify_bundle(path)
    result = read(candidate / "result.json")
    positive = read(control / "control.json")
    start, finished = instant(result["startedAt"]), instant(result["checkedAt"])
    registration = archived_registration(project, DAY, start)
    require(registration == result["sourceRegistration"]
            and instant(registration["readyAt"]) < start <= finished,
            "This capture is not after the original scheduled registration")
    require(result["marketDay"] == DAY.isoformat() and result["priorCloseManifestSha256"] == CLOSE_SHA
            and result["researchAdmission"] is False and result["v9Changed"] is False,
            "Candidate report scope differs")

    funds = {fund["code"]: fund for fund in fund_universe(project)}
    baseline = {row["name"][8:]: row for row in read(CLOSE / "primary/requests.json")
                if row["name"] in {"catalog_" + code for code in CANDIDATES | {CONTROL}}}

    def catalog_receipt(path, code, end, stored):
        verify_bundle(path)
        job, = [row for row in close_jobs([funds[code]], end, DAY) if row["name"] == "catalog_" + code]
        meta, = read(path / "requests.json")
        require(all(meta[key] == value for key, value in job.items()) and successful(meta),
                f"Catalog scope or transport differs: {code}")
        require(meta["requested_at_utc"] == stored["requestedAt"] and meta["sha256"] == stored["sha256"]
                and start <= instant(stored["requestedAt"]) <= instant(stored["completedAt"]),
                f"Actual capture time or hash differs: {code}")
        body = response_body(path, meta)
        rows = catalog_check(meta, body, code, DAY, end)["rows"]
        require(rows == stored["rows"], f"Official record differs: {code}")
        return meta, rows

    def prior(code):
        meta = baseline[code]
        require(successful(meta), f"Scheduled catalog is unavailable: {code}")
        rows = catalog_check(meta, response_body(CLOSE / "primary", meta), code, DAY, DAY)["rows"]
        return {"rows": rows, "sha256": meta["sha256"], "requestedAt": meta["requested_at_utc"]}

    for name, end in (("dec11", DAY), ("publication_window", THROUGH)):
        records = result["catalogs"][name]
        require(set(records) == CANDIDATES, "Candidate set differs")
        for code, stored in records.items():
            meta, rows = catalog_receipt(candidate / "catalogs" / name / code, code, end, stored)
            require(stored["code"] == code and stored["state"] == "verified" and
                    stored["scope"] == name and stored["start"] == str(DAY) and stored["end"] == str(end)
                    and stored["url"] == meta["url"] and stored["effectiveUrl"] == meta["effective_url"]
                    and stored["httpStatus"] == meta["status"] and stored["bytes"] == meta["bytes"]
                    and stored["curlExit"] == meta["exit_code"] and stored["error"] is None
                    and instant(stored["completedAt"]) <= finished and not rows,
                    f"Recorded verified empty result differs: {code}")
    for code in CANDIDATES:
        before = prior(code)
        require(before == result["baselineDec11"][code] and not before["rows"] and
                all(not changes for changes in result["dec11Changes"][code].values()) and
                before["sha256"] == result["catalogs"]["dec11"][code]["sha256"],
                f"Comparison to the scheduled closing baseline differs: {code}")
    require(not result["documents"], "Unexpected candidate documents require semantic review")

    control_row, control_rows = catalog_receipt(control / "catalog", CONTROL, DAY, positive)
    require(positive["code"] == CONTROL and instant(positive["requestedAt"]) >= finished
            and len(control_rows) == 2 and control_rows == prior(CONTROL)["rows"]
            and positive["priorMatchesExactly"] is True
            and prior(CONTROL)["sha256"] == control_row["sha256"],
            "The contemporaneous positive catalog was not independently reproduced")
    return {"status": "verified", "candidateCatalogs": 8, "emptyCatalogs": 8,
            "positiveControlRows": len(control_rows), "verifiedAt": result["checkedAt"],
            "positiveControlCompletedAt": positive["completedAt"], "newCandidateDocuments": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=HERE.parents[1])
    parser.add_argument("--check", action="store_true", help="Verify saved catalogs using the original project checks")
    args = parser.parse_args()
    project = args.project.resolve()
    sys.path[:0] = [str(project / "src"), str(project / "scripts")]
    print(json.dumps(verify_report(project), ensure_ascii=False))
