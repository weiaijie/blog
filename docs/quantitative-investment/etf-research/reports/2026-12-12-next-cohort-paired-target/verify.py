"""Cross-check published paired target counts from ending P&L and dates alone."""
from bisect import bisect_right
from collections import Counter
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
summary = json.loads((HERE / "summary.json").read_bytes())
raw = (HERE / "windows.json").read_bytes()
assert sha256(raw).hexdigest() == summary["windowsSha256"]
windows = json.loads(raw)
capital = D(summary["capitalCny"])
target = D(summary["targetAnnualized"])
verified = Counter()


def check(group, stats):
    counts, wins = Counter(), Counter()
    for row in group:
        days = (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
        required_pnl = capital * ((1 + target) ** (D(days) / D("365.25")) - 1)
        a, b = (D(row[s]["pnlCny"]) for s in ("candidate", "reference"))
        need = (a >= required_pnl, b >= required_pnl)
        assert need == tuple(D(row[s]["annualized"]) >= target for s in ("candidate", "reference"))
        counts[need] += 1
        wins[(a > b) - (a < b)] += 1
    assert stats["windows"] == len(group)
    assert stats["target"] == dict(both=counts[True, True], candidateOnly=counts[True, False],
                                   referenceOnly=counts[False, True], neither=counts[False, False])
    assert stats["endingPnlComparison"] == dict(candidateHigher=wins[1], candidateLower=wins[-1], equal=wins[0])


for case, terms in windows.items():
    for years, group in terms.items():
        result = summary["comparisons"][case][years]
        if not group:
            assert (case, years) == ("nasdaq_100", "2") and result["eligibleWindows"] == 0
            assert result["allStarts"] is None and result["nonOverlapping"] is None
            continue
        check(group, result["allStarts"])
        starts = [r["start"] for r in group]
        assert starts == sorted(set(starts))
        i, indices = 0, []
        while i < len(group):
            indices.append(i)
            i = bisect_right(starts, group[i]["end"])
        keep = [group[i] for i in indices]
        assert keep == result["nonOverlapping"]["intervals"]
        check(keep, result["nonOverlapping"])
        verified.update(matureGroups=1, pairedWindows=len(group), strictNonOverlappingWindows=len(keep))
assert verified["pairedWindows"] == summary["jointWindowCount"]
print(json.dumps(dict(verified), sort_keys=True))