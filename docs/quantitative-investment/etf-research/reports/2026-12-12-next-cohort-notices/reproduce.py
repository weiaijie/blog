"""Validate the second ETF cohort's post-registration announcement evidence."""

import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


DAY = date(2026, 12, 11)
THROUGH = date(2026, 12, 14)
CANDIDATES = ("513180", "511130", "518880", "513100")
FOLLOWUP_CODES = ("513180", "511130", "518880")
CONTROL = "513500"
CLOSE = "data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603"
REGISTER = "data/snapshots/etf-expansion-2026-12-11-register-20261212T001500Z-3235095b"
PREPARATION = "reports/2026-12-12-expansion-first-paired-receipt/preparation.json"
EARLY_V9 = "reports/2026-12-12-etf-v9-scheduled-release/notice-refresh/verification.json"
BODY_REVIEW = "reports/2026-12-11-expansion-close-official-notices/review.json"
SOURCES = {
    CLOSE + "/manifest.json": "02434f694da922b5e76c3bd22b30a24ccda75f6e0e52f3ff32b8748c07315a09",
    REGISTER + "/manifest.json": "1ce6e03d43810ce791e6e52fa273f2e2d52551861ada940186e4d41e0afd98b9",
    PREPARATION: "340e0325c8d3842e21538bfdb1a1f977163de2376e8e00525a7d01a04709268a",
    EARLY_V9: "e80eeb459b5d48f69c85044751a24b7946fef16dcdd22905021cb75627c49260",
    BODY_REVIEW: "866d77361bcdc86afe4bc73f4965bbb2b39ea4bf652ae5436cefce633fef6964",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build(project, folder, checked_at=None):
    from audit_suspensions import validate as validate_register
    from collect_etf_expansion import SSE, close_jobs, fund_universe, request, response_body, successful
    from etf_expansion_close_notices import catalog_check
    from etf_research.evidence_archive import safe_path
    from etf_research.policy_events import instant
    from etf_research.publication import read, sha, verify_bundle
    from pypdf import PdfReader
    from verify_etf_expansion_close import verify_close, verify_registration

    project, folder = Path(project).resolve(), Path(folder).resolve()
    raw = folder / "raw"
    verify_bundle(raw)
    for name, digest in SOURCES.items():
        require(sha(safe_path(project, name)) == digest, "Frozen source differs: " + name)
    capture = read(raw / "capture.json")
    start, captured = (instant(capture[key]) for key in ("startedAt", "completedAt"))
    prep = read(safe_path(project, PREPARATION))
    scheduled = verify_registration(project, safe_path(project, REGISTER), require_scheduled=True)
    close = verify_close(project, safe_path(project, CLOSE), require_scheduled=True)
    require(prep["day"] == str(DAY) and prep["completeScheduledPair"] is True
            and prep["comparisons"]["register"] == scheduled
            and scheduled["receiptManifestSha256"] == SOURCES[REGISTER + "/manifest.json"]
            and scheduled["registrationChecks"]["sseRegisterScope"] == "shanghai_funds"
            and scheduled["registrationChecks"]["absenceProvesNoSuspensions"] is False
            and instant(close["readyAt"]) < instant(scheduled["readyAt"]) < start <= captured
            and instant(prep["asOf"]) <= start, "Different or incomplete scheduled registration")

    def stamped(stage, jobs):
        path = raw / stage
        verify_bundle(path)
        records = read(path / "requests.json")
        expected = {job["name"]: job for job in jobs}
        require(len(records) == len(expected) and {row["name"] for row in records} == expected.keys(),
                "Request inventory differs for " + stage)
        began, ready = (instant(capture[stage][key]) for key in ("startedAt", "readyAt"))
        require(start <= began <= ready <= captured, "Bundle timestamps differ: " + stage)
        result = {}
        for row in records:
            job = expected[row["name"]]
            require(all(row[key] == value for key, value in job.items())
                    and began <= instant(row["requested_at_utc"]) <= ready,
                    "Official request scope or clock differs: " + row["name"])
            body = response_body(path, row)
            source = dict(url=row["url"], effectiveUrl=row["effective_url"], requestedAt=row["requested_at_utc"],
                          bundleReadyAt=capture[stage]["readyAt"], httpStatus=row["status"], exitCode=row["exit_code"],
                          error=row["error"] or None, bytes=row["bytes"], sha256=row["sha256"],
                          path=f"raw/{stage}/{row['name']}.body")
            result[row["name"]] = (row, body, source)
        return result

    funds = {fund["code"]: fund for fund in fund_universe(project)}
    old_catalogs = {row["name"][8:]: row for row in read(safe_path(project, CLOSE + "/primary/requests.json"))
                    if row["name"] in {"catalog_" + code for code in (*CANDIDATES, CONTROL)}}
    require(set(old_catalogs) == {*CANDIDATES, CONTROL}, "Scheduled catalog inventory differs")
    original = {}
    for code, row in old_catalogs.items():
        require(successful(row), "Missing scheduled announcement catalog: " + code)
        body = response_body(safe_path(project, CLOSE + "/primary"), row)
        original[code] = catalog_check(row, body, code, DAY, DAY)["rows"]

    def catalogs(stage, codes, end):
        jobs = [row for row in close_jobs([funds[code] for code in codes], end, DAY) if row["name"].startswith("catalog_")]
        result = {}
        for name, (meta, body, source) in stamped(stage, jobs).items():
            code = name[8:]
            try:
                require(successful(meta), "Official catalog transport did not verify")
                rows = catalog_check(meta, body, code, DAY, end)["rows"]
            except (ValueError, KeyError, TypeError) as exc:
                result[code] = dict(state="blocked", source=source, rows=None, reason=str(exc))
            else:
                result[code] = dict(state="verified", source=source, rows=rows, start=str(DAY), end=str(end))
        return result

    daily = catalogs("dec11", CANDIDATES, DAY)
    wide = catalogs("publication_window", CANDIDATES, THROUGH)
    positive = catalogs("positive", (CONTROL,), DAY)[CONTROL]
    require(positive["rows"] == original[CONTROL] and len(positive["rows"]) == 2
            and positive["source"]["sha256"] == old_catalogs[CONTROL]["sha256"],
            "Nonempty same-source control differs")

    register_primary = safe_path(project, REGISTER + "/primary")
    saved_meta = next(row for row in read(register_primary / "requests.json") if row["name"] == "register_all")
    all_rows, _ = validate_register(dict(saved_meta, final_url=saved_meta["effective_url"]),
                                    response_body(register_primary, saved_meta))
    original_url = urlsplit(saved_meta["url"])
    original_query = parse_qsl(original_url.query, keep_blank_values=True)
    new_register_jobs = [
        request("register_" + code, urlunsplit(original_url._replace(query=urlencode(
            [(key, code if key == "secCode" else value) for key, value in original_query]))), SSE)
        for code in FOLLOWUP_CODES
    ]
    refreshed_register = {}
    for name, (meta, body, source) in stamped("targeted_register_followup", new_register_jobs).items():
        code = name[9:]
        rows = None
        try:
            require(successful(meta), "Official targeted registration transport did not verify")
            rows, _ = validate_register(dict(meta, final_url=meta["effective_url"]), body)
            order = lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False)
            same = sorted(rows, key=order) == sorted((row for row in all_rows if row["secCode"] == code), key=order)
        except (ValueError, KeyError, TypeError):
            same = False
        refreshed_register[code] = dict(state="agrees" if same else "blocked", rows=rows, source=source)

    reviewed_before = read(safe_path(project, BODY_REVIEW))
    early = read(safe_path(project, EARLY_V9))
    require(early["postRegistrationNoticeGate"] is True and early["registration"]["readyAt"] == scheduled["readyAt"]
            and early["registration"]["manifestSha256"] == scheduled["receiptManifestSha256"]
            and instant(early["readyAt"]) < start, "The earlier v9 evidence is not for this registration")
    previous_bodies = {row["url"]: row for row in reviewed_before["notices"]}
    catalog_rows = {item["url"]: item for entry in [*daily.values(), *wide.values(), positive]
                    for item in (entry["rows"] or [])}
    jobs = [request("document_" + sha256(url.encode()).hexdigest()[:24], url, SSE) for url in sorted(catalog_rows)]
    documents = {}
    for _, (meta, body, source) in stamped("documents", jobs).items():
        url = meta["url"]
        prior, early_source = previous_bodies.get(url), early["documents"].get(url)
        document = dict(source=source, state="requires_review", publishedDay=catalog_rows[url]["date"])
        if not successful(meta) or prior is None or early_source is None or not (
            meta["sha256"] == prior["bodySha256"] == early_source["responseSha256"]
        ):
            documents[url] = document
            continue
        pdf = PdfReader(raw / "documents" / (meta["name"] + ".body"))
        text = re.sub(r"\s+", "", "".join(page.extract_text() for page in pdf.pages)).replace("：", ":")
        halt = prior["announcedSecondaryOpeningHalt"]
        require(len(pdf.pages) == prior["pages"] and prior["code"] in text and "溢价" in text
                and (halt is None or "开市起至当日10:30停牌" in text)
                and prior["newPrimaryRule"] is None and prior["cashDividend"] is None and prior["split"] is None
                and prior["futureEffectiveDate"] is None, "Official notice body must be reviewed manually")
        documents[url] = dict(document, state="verified_unchanged", pages=len(pdf.pages), code=prior["code"],
                              sha256=meta["sha256"], openingHaltUntil=halt["end"] if halt else None,
                              explicitResumeAt=halt["explicitResumeAt"] if halt else None,
                              distributions=[], shareConversions=[], primaryChanges=[], premiumRisk=True,
                              firstPublishedAt=None, earlierBodyPath=prior["archivedBody"])
    require(all(documents[row["url"]]["state"] == "verified_unchanged" for row in positive["rows"]),
            "Positive control needs full-text review")

    candidates = {}
    for code in CANDIDATES:
        issues = []
        if daily[code]["rows"] != original[code] or wide[code]["rows"] != original[code]:
            issues.append("official_catalog_requires_review")
        same_document_scope = all(row["date"] == str(DAY) for row in (wide[code]["rows"] or []))
        if not same_document_scope:
            issues.append("later_dated_announcements_require_review")
        notices = [documents[row["url"]] for row in (wide[code]["rows"] or [])]
        if any(row["state"] != "verified_unchanged" for row in notices):
            issues.append("announcement_body_requires_review")
        register_rows = scheduled["coveredFundIntervals"][code]
        if code in refreshed_register:
            target = refreshed_register[code]
            compare = target["state"] == "agrees"
        else:
            target = scheduled["registrationChecks"]["targetedFundChecks"][code]
            compare = target["state"] == "rows_agree" and target["fullRowsOnDay"] == len(register_rows)
        if not compare or register_rows is None:
            issues.append("official_registration_scope_conflict_or_unknown")
        candidates[code] = dict(
            state="verified" if not issues else "blocked",
            register=dict(state="aligned" if compare else "blocked", rows=register_rows,
                          sourceScope="shanghai_funds", targeted=target, absenceProvesNoSuspensions=False),
            catalogs=dict(dec11=daily[code], publication_window=wide[code]), announcements=notices,
            blocking=issues, unknown=["complete_independent_intraday_coverage", "exact_execution_availability"],
        )
        if code == "513100":
            candidates[code]["separateMarketStatus"] = reviewed_before["separateMarketStatus"][code]

    if checked_at is None:
        checked_at = datetime.now(timezone.utc).isoformat()
    require(captured <= instant(checked_at), "Review date is before actual evidence arrived")
    return dict(
        status="verified" if all(row["state"] == "verified" for row in candidates.values()) else "blocked",
        marketDay=str(DAY), catalogThrough=str(THROUGH), startedAt=capture["startedAt"],
        capturedAt=capture["completedAt"], checkedAt=checked_at, rawManifestSha256=sha(raw / "manifest.json"),
        frozenEvidence=SOURCES, sourceRegistration=dict(receipt=Path(REGISTER).name, readyAt=scheduled["readyAt"],
            manifestSha256=scheduled["receiptManifestSha256"]),
        priorCloseManifestSha256=SOURCES[CLOSE + "/manifest.json"], priorV9=dict(path=EARLY_V9, readyAt=early["readyAt"]),
        candidates=candidates, positiveControl=dict(positive, code=CONTROL, matchesScheduled=True, documentCount=2),
        researchAdmission=False, replayVersionPublished=False,
    )


def verify(project, folder=Path(__file__).resolve().parent):
    folder = Path(folder)
    proof = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
    require(build(project, folder, proof["checkedAt"]) == proof, "Archived second-cohort evidence differs")
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--folder", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    sys.path[:0] = [str(args.project / "src"), str(args.project / "scripts")]
    if args.build:
        proof = build(args.project, args.folder)
        with (args.folder / "evidence.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(proof, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    else:
        proof = verify(args.project, args.folder)
    print(f"{proof['status']} {proof['checkedAt']} "
          + ", ".join(f"{code}:{len(row['announcements'])} notices" for code, row in proof["candidates"].items()))

