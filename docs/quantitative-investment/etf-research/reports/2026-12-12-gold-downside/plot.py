"""Render the published account paths and joint-loss-day counts from their machine files."""
import argparse
import csv
import hashlib
import json
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager, ticker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--font", type=Path, help="Optional Simplified Chinese OpenType font (e.g. Noto Sans CJK SC)")
    args = parser.parse_args()
    if args.font:
        font_manager.fontManager.addfont(str(args.font))
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=args.font).get_name()
    else:
        plt.rcParams["font.family"] = ["Noto Sans CJK SC", "Microsoft YaHei", "sans-serif"]
    data = json.loads((args.directory / "results.json").read_bytes())
    source = args.directory / "daily.csv"
    if hashlib.sha256(source.read_bytes()).hexdigest() != data["dailySha256"]:
        raise ValueError("Daily path checksum differs from the summary")
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    dates = [date.fromisoformat(data["firstClose"])] + [date.fromisoformat(r["date"]) for r in rows]
    fig, (net, counts) = plt.subplots(2, 1, figsize=(9.0, 6.0), height_ratios=(1.6, 1.0), layout="constrained")
    for ax in (net, counts):
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_axisbelow(True)
    for side, label, color in [("candidate", "股 45% · 债 45% · 黄金 10%", "#996600"),
                               ("reference", "股债各 50%", "#315b7c")]:
        values = [float(data["capitalCny"]) / 10000]
        values.extend((float(r[side + "PriorEquity"]) + float(r[side + "Pnl"])) / 10000 for r in rows)
        net.plot(dates, values, label=label, color=color, linewidth=1.6)
    net.set_title("同样 10 万元起步，两种人民币组合的收盘资产", loc="left")
    net.set_ylabel("万元")
    net.set_xlim(dates[0], dates[-1])
    net.grid(axis="y", alpha=0.2)
    net.legend(loc="upper left", frameon=False)
    years = list(data["jointDownByYear"])
    left = [0] * len(years)
    for category, label, color in [("referenceLossAvoided", "持金后当日未亏", "#428673"),
                                   ("referenceLossReduced", "仍亏但少亏", "#95c1b6"),
                                   ("worse", "持金后多亏", "#cd7867")]:
        values = []
        for year in years:
            group = data["jointDownByYear"][year]
            if group["referenceLost"] != group["days"] or group["sameReturn"]:
                raise ValueError("Chart categories do not partition current groups")
            values.append(group["days"] - group["candidateHigher"] if category == "worse" else group[category])
        counts.barh(years, values, left=left, label=label, color=color)
        for index, num in enumerate(values):
            if num:
                counts.text(left[index] + num / 2, index, str(num), va="center", ha="center", fontsize=9)
        left = [a + b for a, b in zip(left, values)]
    count = data["groups"]["jointDown"]["days"]
    counts.set_title(f"{count} 个股债同跌日，按两组各自的日收益率比较", loc="left")
    counts.invert_yaxis()
    counts.set_xlabel("交易日数（2023、2026 均为部分年份）")
    counts.xaxis.set_major_locator(ticker.MaxNLocator(integer=True, nbins=7))
    counts.legend(loc="upper center", bbox_to_anchor=(0.5, -0.36), ncols=3, frameon=False)
    fig.savefig(args.directory / "comparison.png", dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    main()
