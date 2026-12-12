"""Reproduce the second-cohort December 11 continuation in a separate research report."""
import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
import sys
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ETF_EXPANSION_PROJECT_ROOT", HERE.parents[1])).resolve()
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from build_etf_expansion_followup import inputs as followup_inputs
import build_etf_nasdaq_scope as nasdaq
from collect_etf_expansion import quote_observation
from dec11_market_data import admitted
from etf_expansion_prices import audit_prices
from etf_expansion_replay import common_sessions, plans_for
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle
from interactive_backtest import encode
from nov23_market_data import quote_extension
from verify_dec11_replay_inputs import CLOSE, CLOSE_SHA, DAY
from verify_etf_expansion_close import verify_close, verify_registration
from verify_etf_v9_announcement_refresh import verify as verify_v9_notices


PILOT = "reports/2026-12-12-pilot-dec11-pairs/reproduce.py"
PILOT_SHA = "eb206abaaa6c8f0052f2853069d7ebb4612baef8c12b8e6120fdf53264fcab19"
WINDOW = "reports/2026-12-11-expansion-drawdown-replays/reproduce.py"
WINDOW_SHA = "1c765efa7332df33d0f19bf38be953f2c75d2b97ef3979e10b3b71e8c1579c17"
BASE = "reports/2026-12-11-expansion-next-pairs"
BASE_SHA = "952237f7900ba6b9ec8de33cb46cb2c3533a59218a6a0e14d5d5430db311aec1"
NASDAQ_BASE = "reports/2026-12-11-nasdaq-post-gap/release/comparison.json"
NASDAQ_SHA = "eab80e75cf63e91e91b0c7693fc45535b18280553aa428a0b7388ec42e9f913c"
PRE_GAP = "reports/2026-12-11-nasdaq-pre-gap/release/comparison.json"
PRE_GAP_SHA = "5f6a5e18200d405fb6e62dbe50e5b9421ad3c5b921ffea6da1e9e06d2f834ace"
SUPPLEMENT = "reports/2026-12-11-expansion-close-complete/complete.json"
SUPPLEMENT_SHA = "42ca5950c30cc7c2d8c348495212ea04ea0cdacd70bc9264b22a69e6ccf5a8b2"
REGISTER = "etf-expansion-2026-12-11-register-20261212T001500Z-3235095b"
REGISTER_SHA = "1ce6e03d43810ce791e6e52fa273f2e2d52551861ada940186e4d41e0afd98b9"
V9_NOTICE = "reports/2026-12-12-etf-v9-scheduled-release/notice-refresh"
V9_NOTICE_SHA = "d32ed300c1a3fc1032d3cd706e769dde6ec7e32dabd4835f68b9f5a31b6ab19a"
NOTICE = "reports/2026-12-12-next-cohort-notices"
NOTICE_SHA = "a341ff73cdc3cddee20d0a9789dd06c3bc08b7c573b2ecdd63d94a70add22f78"
NOTICE_TOOL_SHA = "5f0f7af82c3a48d86e6b462ebf5c7d777ff757cd5f4de33b9836e9b4e82d3ee9"
ANCHOR = date(2026, 12, 10)
CANDIDATES = {"513180": "hang_seng_tech", "511130": "long_government",
              "518880": "gold", "513100": "nasdaq_100"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(relative, digest):
    path = safe_path(ROOT, relative)
    require(sha(path) == digest, "Source digest differs: " + relative)
    return read(path)


def quote_record(path, source, code, cutoff):
    meta, = (entry for entry in read(path.parent / "requests.json") if entry["name"] == path.stem)
    observation, bar, _ = quote_observation(path.parent, meta, source, code, DAY)
    require(observation["state"] == "present" and bar is not None
            and instant(observation["requestedAt"]) <= cutoff,
            f"{source} did not return an observable {code} close")
    return path, meta


def archived_sohu(relative, member, row, scratch):
    archive_path = safe_path(ROOT, relative)
    parts = Path(member).parts
    require(archive_path.name == "captures.zip" and len(parts) == 2 and all(p not in (".", "..") for p in parts),
            "Unexpected archived Sohu path")
    folder = archive_path.parent
    verifier = run_path(str(folder / "verify_close_controls.py"))
    batch, name = parts
    meta, body = next((meta, body) for batch_key, meta, body in verifier["archived_records"](folder)
                      if batch_key == batch and meta["name"] + ".body" == name)
    require(sha256(body).hexdigest() == row["responseSha256"] and meta["requested_at_utc"] == row["requestTime"]
            and meta["url"] == row["url"], "Archived Sohu does not match the later reconciliation")
    unpacked = scratch / batch
    unpacked.mkdir()
    quote = unpacked / name
    quote.write_bytes(body)
    (unpacked / "requests.json").write_text(json.dumps([meta]), encoding="utf-8")
    return quote


def quote_locations(code, close_row, supplement, cutoff, scratch):
    if close_row["threeSourceOhlc"]:
        out = []
        for row in close_row["quoteChecks"]["sohu"]:
            if row["state"] == "present":
                filename = row["name"] + ".body"
                primary = CLOSE / "primary" / filename
                path = primary if primary.is_file() else CLOSE / "retries" / filename
                out.append((path, path.relative_to(ROOT).as_posix()))
        return "scheduled", out

    info = supplement["funds"][code]
    require(info["state"] == "matched", f"{code}: supplemental price remained unmatched")
    out = []
    origin = "supplemental"
    for row in info["attempts"]:
        if row["matchesOriginalOfficialAndSina"] is True:
            relative, _, member = row["source"].partition("#")
            require(instant(row["requestTime"]) <= cutoff, f"{code}: price observation is after cutoff")
            if member:
                origin = "cross_receipt"
                out.append((archived_sohu(relative, member, row, scratch), row["source"]))
                continue
            path = safe_path(ROOT, relative)
            digest = supplement["supplementalSeals"][path.parent.name]
            require(sha(path.parent / "manifest.json") == digest and sha(path) == row["responseSha256"]
                    and instant(row["requestTime"]) <= cutoff,
                    f"{code}: supplemental source bytes or receipt clock differ")
            verify_bundle(path.parent)
            out.append((path, relative))
    return origin, out


def last_quote(code, old, close_row, supplement, cutoff, liquidity, sessions):
    size = close_row["volume"]
    require(size["status"] == "confirmed", f"{code}: trade volume or amount check failed")
    base = {kind + "_" + code: quote_record(CLOSE / "primary" / (kind + "_" + code + ".body"),
                                            kind, code, cutoff) for kind in ("official", "sina")}
    with TemporaryDirectory(prefix="etf-dec11-sohu-") as output:
        origin, paths = quote_locations(code, close_row, supplement, cutoff, Path(output))
        require(paths, f"{code}: no verified Sohu observation")
        checks = []
        for path, reference in paths:
            sohu = quote_record(path, "sohu", code, cutoff)
            sources = dict(base, **{"sohu_" + code: sohu})
            start = date.fromisoformat(parse_qs(urlsplit(sohu[1]["url"]).query)["start"][0])
            added, _, _, overlap = quote_extension(code, old, (DAY,), sources, anchor=ANCHOR, through=DAY,
                                                  sohu_start=start)
            checks.append({"sohu": reference, "unchangedOverlapDays": overlap,
                           "sourceSha256": {name: receipt["sha256"] for name, (_, receipt) in sources.items()}})
        latest = added[DAY]
    samples = dict(liquidity["verifiedDailyAmountCny"], **{str(DAY): size["tradedAmountCny"]})
    sample_days = [str(day) for day in sessions[-liquidity["lookback"]:]]
    tail = {day: samples[day] for day in sample_days}
    amount = median(Decimal(amount) for amount in tail.values())
    require(len(tail) == liquidity["lookback"] and amount >= Decimal(liquidity["thresholdCny"]),
            f"{code}: appended interval failed the original median liquidity gate")
    return latest, dict(priceSource=origin, ohlcCny=[latest.open, latest.high, latest.low, latest.close],
                        volume=size, sourceRechecks=checks, liquidity=dict(
                            **{k: liquidity[k] for k in ("lookback", "thresholdCny")},
                            first=sample_days[0], last=sample_days[-1], medianAmountCny=amount))


def notice_inputs(register, close):
    cross = safe_path(ROOT, V9_NOTICE)
    require(sha(cross / "manifest.json") == V9_NOTICE_SHA, "The original v9 notice review differs")
    v9 = verify_v9_notices(ROOT, cross)
    path = safe_path(ROOT, NOTICE)
    require(sha(path / "evidence.json") == NOTICE_SHA and sha(path / "reproduce.py") == NOTICE_TOOL_SHA,
            "Second-cohort raw review or verifier differs")
    fresh = run_path(str(path / "reproduce.py"))["verify"](ROOT)
    identity = {"receipt": REGISTER, "readyAt": register["readyAt"], "manifestSha256": REGISTER_SHA}
    require(fresh["sourceRegistration"] == v9["registration"] == identity
            and fresh["priorCloseManifestSha256"] == close["receiptManifestSha256"]
            and fresh["marketDay"] == str(DAY) and fresh["researchAdmission"] is False
            and fresh["status"] in ("verified", "blocked") and v9["postRegistrationNoticeGate"] is True,
            "Notice review does not reproduce the same actual timed registration")
    require(instant(register["readyAt"]) < instant(fresh["startedAt"]) <= instant(fresh["checkedAt"])
            and instant(v9["readyAt"]) <= instant(fresh["checkedAt"]),
            "Announcement rechecks must actually be observed after registration")
    return fresh, v9


def execution_rule(code, close_row, register, notices, original_notice_summary):
    check = notices["candidates"][code]
    official_rows = register["coveredFundIntervals"][code]
    baseline = close_row["catalog"]
    require(check["state"] == "verified" and baseline["status"] == "complete"
            and baseline["fromDate"] == baseline["through"] == str(DAY)
            and set(check["catalogs"]) == {"dec11", "publication_window"}
            and all(item["state"] == "verified" for item in check["catalogs"].values())
            and check["catalogs"]["dec11"]["rows"] == baseline["rows"],
            f"{code}: announcement differences still require review")
    require(official_rows is not None and check["register"]["state"] == "aligned"
            and check["register"]["rows"] == official_rows,
            f"{code}: Shanghai registration evidence is absent or differs")
    if code != nasdaq.CODE:
        require(official_rows == [] and baseline["count"] == 0 and check["announcements"] == [],
                f"{code}: new candidate event or trading restriction still requires review")
        return False

    proof = original_notice_summary["officialCatalogs"][code]
    reviewed = [row for row in check["announcements"] if row["openingHaltUntil"]]
    require(proof["state"] == "unchanged" and proof["count"] == baseline["count"] == 2
            and len(reviewed) == 1 and reviewed[0]["openingHaltUntil"] == "10:30"
            and reviewed[0]["publishedDay"] == str(DAY)
            and all(not row["distributions"] and not row["shareConversions"]
                    for row in check["announcements"])
            and {row["source"]["url"] for row in check["announcements"]} == {item["url"] for item in baseline["rows"]}
            and all(original_notice_summary["documents"][row["source"]["url"]]["responseSha256"] == row["sha256"]
                    for row in check["announcements"]),
            "Nasdaq requires the same two reviewed announcements and a 10:30 halt")
    targets = register["registrationChecks"]["targetedFundChecks"][code]
    date_key = DAY.strftime("%Y%m%d")
    require(targets["state"] == "rows_agree" and targets["targetedRowsOnDay"] == len(official_rows) == 1
            and all(row["secCode"] == code and row["startStopDate"] == row["endStopDate"] == date_key
                    and row["startStopType"] == "LSTP" and row["stopTime"] == "915" for row in official_rows),
            "Nasdaq opening halt does not reproduce the targeted and full register")
    return True


def checked_market(base_dir, register_dir):
    config, market, cases, _ = followup_inputs(base_dir / "notice-bodies")
    (base, calendar, anchors, halts), audit, _ = admitted(register_dir)
    require(base.sessions == (*market["calendar"], DAY) and calendar[-1] == DAY
            and audit["registration"]["receiptManifestSha256"] == REGISTER_SHA,
            "The independently admitted anchor calendar is different")
    for code, new_bars in anchors.items():
        old = market["bars"][code]
        require(new_bars.keys() == old.keys() | {DAY} and all(new_bars[day] == row for day, row in old.items()),
                f"{code}: old benchmark prices drifted")
        market["bars"][code] = new_bars
        market["windows"][code] = (market["windows"][code][0], DAY)
    require([row for row in market["events"] if row.symbol in anchors] == list(base.dividends),
            "An anchor distribution changed")
    market.update(calendar=base.sessions, halts=market["halts"] | halts)
    return config, market, cases


def pair_deltas(pair):
    for period in pair["sides"].values():
        for row in period.values():
            for field in ("worstPnl", "maximumDrawdown"):
                before, after = row["before"].get(field), row["after"].get(field)
                row["change"][field] = (Decimal(str(after)) - Decimal(str(before))
                                        if before is not None and after is not None else None)
    return pair


def latest_replays(config, case, market, pair, audit):
    weights, capital, plays = plans_for(config, case, market["bars"], market["events"],
                                       market["halts"], market["instruments"])
    require(weights == pair["weights"], "The paired replay allocation does not match its summary")
    days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
    scope = {"weights": weights, "capital": capital, "plays": plays}
    outputs = {}
    for years in (1, 2):
        new = {side: periods[years]["newWindows"] for side, periods in pair["sides"].items()}
        if not any(new.values()):
            require(not any(periods[years]["after"]["count"] for periods in pair["sides"].values()),
                    "A supported term has no new paired maturity")
            outputs[years] = None
            continue
        require(all(len(entries) == 1 for entries in new.values()), "A maturity is missing a paired side")
        selected = {side: json.loads(encode(entries[0]["outcome"])) for side, entries in new.items()}
        start, = {date.fromisoformat(row["start"]) for row in selected.values()}
        timeline = tuple(day for day in days if start <= day <= DAY)
        require(timeline[0] == start and timeline[-1] == DAY, "The new replay does not end at the target close")
        result = audit["replay"](case["name"], years, timeline, scope, selected, market)
        fields = ("comparison", "duration", "start", "end", "lines", "orders", "summary")
        outputs[years] = {field: result[field] for field in fields}
        for side, entries in new.items():
            terminal = [order for order in result["orders"][side] if order["day"] == DAY]
            account = entries[0]["account"]
            require(terminal == account["ordersOnMaturity"] and len(timeline) == account["checkedDays"],
                    "The paired daily path differs from the archived maturity orders")
    return outputs


def build():
    old = checked(BASE + "/comparisons.json", BASE_SHA)
    old_nasdaq = checked(NASDAQ_BASE, NASDAQ_SHA)
    pre_gap = checked(PRE_GAP, PRE_GAP_SHA)
    supplement = checked(SUPPLEMENT, SUPPLEMENT_SHA)
    register_dir = safe_path(ROOT, "data/snapshots/" + REGISTER)
    close = verify_close(ROOT, CLOSE, require_scheduled=True)
    register = verify_registration(ROOT, register_dir, require_scheduled=True)
    require(register["receiptManifestSha256"] == REGISTER_SHA and close["receiptManifestSha256"] == CLOSE_SHA
            and register["registrationChecks"]["sseRegisterScope"] == "shanghai_funds"
            and instant(close["readyAt"]) < instant(register["readyAt"]),
            "The original scheduled close/register pair differs")
    close_rows = read(CLOSE / "result.json")["checks"]
    notices, v9 = notice_inputs(register, close)
    cutoff = instant(notices["checkedAt"])
    config, market, case_rows = checked_market(safe_path(ROOT, BASE), register_dir)
    earlier_days = market["calendar"][:-1]
    scoped, nasdaq_price, conflicts = nasdaq.scoped_prices(earlier_days)
    nasdaq_notices = nasdaq.scoped_notices()
    scope, dividends, opening = nasdaq.candidate_inputs(nasdaq_price, nasdaq_notices, frozenset(earlier_days))
    require(scope == (nasdaq.START, ANCHOR) and set(conflicts) == {str(nasdaq.GAP)},
            "The Nasdaq report cannot cross the unresolved 2025 amount gap")
    _, _, historical_price = audit_prices()
    market["bars"][nasdaq.CODE] = scoped
    market["windows"][nasdaq.CODE] = scope
    market["instruments"][nasdaq.CODE] = nasdaq.InstrumentRules(100, Decimal(".001"), False)
    market["events"].extend(dividends)
    market["halts"].update(opening)

    cases = {row["name"]: row for row in (*case_rows, *config["comparisons"]) if row["name"] in CANDIDATES.values()}
    require(set(cases) == set(CANDIDATES.values()), "The same four comparison configurations are required")
    baselines = {row["name"]: row for row in (*old["comparisons"], old_nasdaq["comparison"])}
    tools = {path: safe_path(ROOT, path) for path in (PILOT, WINDOW)}
    require(sha(tools[PILOT]) == PILOT_SHA and sha(tools[WINDOW]) == WINDOW_SHA,
            "Approved comparison or paired replay tool differs")
    replay = run_path(str(tools[PILOT]))["compare_release"]
    window = run_path(str(tools[WINDOW]))

    pairs, blockers, evidence, details = [], {}, {}, {}
    for code, name in CANDIDATES.items():
        try:
            scope_halt = execution_rule(code, close_rows[code], register, notices, v9)
            historical = nasdaq_price if code == nasdaq.CODE else historical_price["funds"][code]
            bar, proof = last_quote(code, market["bars"][code], close_rows[code], supplement,
                                    cutoff, historical["liquidity"], market["calendar"])
        except (KeyError, OSError, ValueError, ArithmeticError) as error:
            blockers[code] = {"case": name, "reason": str(error).replace(str(ROOT) + os.sep, "")}
            continue
        market["bars"][code] = {**market["bars"][code], DAY: bar}
        market["windows"][code] = (market["windows"][code][0], DAY)
        if scope_halt:
            market["halts"].add((DAY, code))
        proof.update(openingHaltUntil="10:30" if scope_halt else None,
                     intersectingOfficialRegisterRows=len(register["coveredFundIntervals"][code]),
                     catalogRows=close_rows[code]["catalog"]["count"])
        evidence[code] = proof
        pair = pair_deltas(replay(config, cases[name], market, baselines[name]))
        pairs.append(pair)
        details[name] = latest_replays(config, cases[name], market, pair, window)
    post_gap = next((pair for pair in pairs if pair["name"] == CANDIDATES[nasdaq.CODE]), None)
    return dict(
        scope="isolated_second_cohort_historical_research", priorThrough=ANCHOR, through=DAY,
        inputsAsOf=cutoff.isoformat(), positionsPublished=False, productionV9Changed=False,
        forwardAccountsChanged=False, actualExecutionVerified=False, independentIntradayCoverage=False,
        independentShenzhenRegister=None, scheduledPair=dict(close=close["readyAt"], register=register["readyAt"]),
        nasdaq=dict(fullHistory="blocked", gapDate=nasdaq.GAP, gapIssues=conflicts,
                    preGapChanged=False, preGapSha256=PRE_GAP_SHA,
                    preGap=dict(firstSession=pre_gap["firstSession"], lastSession=pre_gap["lastSession"],
                                sessionCount=pre_gap["sessionCount"], sourcePath=PRE_GAP),
                    postGap=dict(firstSession=nasdaq.START, lastSession=post_gap["through"] if post_gap else ANCHOR,
                                 sessionCount=post_gap["sessionCount"] if post_gap else old_nasdaq["sessionCount"],
                                 case=CANDIDATES[nasdaq.CODE], status="continued" if post_gap else "blocked")),
        sourceSha256=dict(config=sha(nasdaq.CONFIG), followupBaseline=BASE_SHA, nasdaqBaseline=NASDAQ_SHA,
                          scheduledClose=CLOSE_SHA, scheduledRegister=REGISTER_SHA, supplement=SUPPLEMENT_SHA,
                          postRegistrationReview=NOTICE_SHA,
                          v9NoticeManifest=V9_NOTICE_SHA),
        candidateEvidence=evidence, blocked=blockers, pairs=pairs,
    ), details


def package(report, details):
    report_body = encode(report) + b"\n"
    files = {"results.json": report_body}
    catalog = {}
    for case, periods in details.items():
        catalog[case] = {}
        for years, row in periods.items():
            if row is None:
                catalog[case][years] = None
                continue
            filename = f"replays/{case}-{years}.json"
            body = encode(row) + b"\n"
            files[filename] = body
            catalog[case][years] = {"latest": dict(
                path="reports/2026-12-12-next-cohort-dec11/" + filename, sha256=sha256(body).hexdigest(),
                start=row["start"], end=row["end"],
            )}
    index = dict(schemaVersion=1, through=DAY, sourceResultsSha256=sha256(report_body).hexdigest(),
                 windows=catalog)
    files["replays/index.json"] = encode(index) + b"\n"
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write results and paired replays into a new directory")
    args = parser.parse_args()
    report, details = build()
    files = package(report, details)
    if args.output is None:
        require({item.relative_to(HERE).as_posix() for item in (HERE / "replays").iterdir()} ==
                files.keys() - {"results.json"}, "Unexpected paired replay files")
        for name, body in files.items():
            require(body == (HERE / name).read_bytes(), "Recomputed result differs: " + name)
        print(f"PASS: archived results and {len(files) - 2} paired December 11 replays reproduced")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "replays").mkdir()
        for name, body in files.items():
            with (args.output / name).open("xb") as stream:
                stream.write(body)
        print(f"Archived results and {len(files) - 2} paired December 11 replays")


if __name__ == "__main__":
    main()
