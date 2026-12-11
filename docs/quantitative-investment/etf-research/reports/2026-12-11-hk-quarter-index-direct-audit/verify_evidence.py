"""Verify the arithmetic and, optionally, the saved source responses."""

import argparse
import base64
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
from html import unescape
import json
from pathlib import Path
import re


def digest(data, algorithm):
    return hashlib.new(algorithm, data).hexdigest()


def text(data):
    payload = gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data
    return payload.decode("utf-8", errors="replace")


def close_weight(rows, net_assets):
    return [
        (Decimal(row["secFairValueUsd"]) * 100 / Decimal(net_assets)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        for row in rows
    ]


def verify_sec_schedule(html, entries, net_assets):
    # Find KTEC's portfolio schedule and end at its net-asset reconciliation.
    heading = r"KraneShares\s+Hang Seng TECH Index ETF</b>"
    continued = re.search(heading + r" \(concluded\)", html)
    start = list(re.finditer(heading, html[:continued.start()]))[-1].start()
    end = html.index(f"{net_assets:,}", continued.end())
    portfolio = html[start:end]
    holdings = {}
    for row in re.findall(r"<tr(?:\s[^>]*)?>(.*?)</tr>", portfolio, re.S):
        cells = [
            " ".join(unescape(re.sub(r"<[^>]+>", " ", cell)).split())
            for cell in re.findall(r"<td(?:\s[^>]*)?>(.*?)</td>", row, re.S)
        ]
        cells = [cell for cell in cells if cell and cell != "$"]
        if len(cells) == 3 and cells[2].replace(",", "").isdigit():
            holdings[cells[0].rstrip("*")] = int(cells[2].replace(",", ""))
    for entry in entries:
        assert holdings[entry["secSecurityName"]] == entry["secFairValueUsd"]
    assert re.search(r"NET\s+ASSETS\s*-\s*100%", re.sub(r"<[^>]+>", " ", portfolio))


def verify_archive(root, evidence):
    responses = {}
    for receipt in evidence["receipts"]:
        name = receipt["name"]
        raw = (root / f"{name}.raw").read_bytes()
        assert len(raw) == receipt["size"], name
        assert digest(raw, "sha256") == receipt["sha256"], name
        responses[name] = raw

    control = evidence["trahkControl"]
    live = responses["tra-latest"]
    assert live == responses["tra-asof"] == responses["tra-date"]
    live_index = json.loads(text(live))["Fund"]["Index_top_10"]
    old_index = json.loads(text(responses["trahk-oct3-api"]))["Fund"]["Index_top_10"]
    assert live_index["Index_top_10_date"] == control["liveIndexWeightDate"]
    assert old_index["Index_top_10_date"] == control["archiveApiActualWeightDate"]
    assert len(live_index["Index_top_10_item"]) == len(old_index["Index_top_10_item"]) == 10
    assert json.loads(responses["cdx-trahk-api"]) == []

    page_raw = responses["trahk-oct3-saved"]
    cdx_page = json.loads(responses["cdx-trahk-page-prefix"])[1]
    b32_sha1 = base64.b32encode(bytes.fromhex(digest(page_raw, "sha1"))).decode()
    assert cdx_page[0] == "20261003090024"
    assert cdx_page[3] == b32_sha1 == control["archivePageBase32Sha1"]
    html = text(page_raw)
    index_block = html.split("Index Top Holdings", 1)[1].split("</table>", 1)[0]
    assert 'class="holdingsAsOfDate"></span>' in index_block
    assert 'id="compositionTable3"' in index_block
    assert index_block.count("<tr>") == 1 and "<td" not in index_block

    ktec = evidence["ktecRejectedWeights"]
    verify_sec_schedule(text(responses["ktec-sec"]), ktec["rows"], ktec["fundNetAssetsUsd"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive-root", type=Path)
    args = parser.parse_args()
    evidence = json.loads(Path(__file__).with_name("evidence.json").read_text(encoding="utf-8"))
    assert evidence["asOf"] == "2026-09-30"
    assert evidence["indexWeights"] == {"HSI": None, "HSTECH": None}
    assert evidence["originalFirstPublishedAt"] is None
    ktec = evidence["ktecRejectedWeights"]
    rows = ktec["rows"]
    assert len(rows) == len({row["hkCode"] for row in rows}) == 10
    weights = close_weight(rows, ktec["fundNetAssetsUsd"])
    assert weights == [Decimal(row["deckDisplayWeightPct"]) for row in rows]
    assert sum(weights) == Decimal(ktec["roundedWeightSumPct"])
    if args.archive_root:
        verify_archive(args.archive_root, evidence)
    print(f"PASS. HSI/HSTECH remain unknown. KTEC fund reconciliation: {sum(weights)}%.")


if __name__ == "__main__":
    main()
