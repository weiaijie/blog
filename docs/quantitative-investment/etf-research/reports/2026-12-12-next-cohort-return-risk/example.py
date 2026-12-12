"""Replay and optionally chart the deepest Hang Seng Tech drawdown among target-reaching two-year starts."""
import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from etf_expansion_replay import common_sessions, plans_for
from interactive_backtest import encode

CASE = "hang_seng_tech"
WINDOWS_SHA = "56cd3e35e64bbe577f1bdedeb74073b697cce8ab0dfcfeef8599f4a8c9f1c0d5"
PAIRED = "reports/2026-12-12-next-cohort-paired-target/reproduce.py"
PAIRED_SHA = "51f2d02f052241871eb092e3a25e7f98754c68b80da05c6b95bf66717788bbfa"
AUDIT = "reports/2026-12-11-expansion-drawdown-replays/reproduce.py"
AUDIT_SHA = "1c765efa7332df33d0f19bf38be953f2c75d2b97ef3979e10b3b71e8c1579c17"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(path, expected):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, "Changed input: " + path.name)
    return data


def build():
    rows = json.loads(pinned(HERE / "windows.json", WINDOWS_SHA))[CASE]["2"]
    hits = [r for r in rows if Decimal(r["candidate"]["annualized"]) >= Decimal("0.04")
            and Decimal(r["candidate"]["max_drawdown"]) < Decimal("-0.15")]
    chosen = min(hits, key=lambda r: (Decimal(r["candidate"]["max_drawdown"]), r["start"]))
    require(len(rows) == 243 and len(hits) == 125
            and (chosen["start"], chosen["end"]) == ("2024-09-23", "2026-09-23"), "Example selection differs")
    pinned(ROOT / PAIRED, PAIRED_SHA)
    paired = run_path(str(ROOT / PAIRED))
    source = paired["SOURCE"]
    prior = json.loads(pinned(ROOT / source, paired["SOURCES"][source]))
    config, market = paired["load_inputs"](prior)
    case = next(c for c in config["comparisons"] if c["name"] == CASE)
    weights, capital, plays = plans_for(config, case, market["bars"], market["events"], market["halts"],
                                       market["instruments"])
    days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
    chosen_days = tuple(d for d in days if chosen["start"] <= d.isoformat() <= chosen["end"])
    pinned(ROOT / AUDIT, AUDIT_SHA)
    replay = run_path(str(ROOT / AUDIT))["replay"]
    scope = dict(plays=plays, weights=weights, capital=capital)
    result = json.loads(encode(replay(CASE, 2, chosen_days, scope, {}, market)))
    require((result["start"], result["end"]) == (chosen["start"], chosen["end"]), "Replay dates differ")
    for side in ("candidate", "reference"):
        measured = result["summary"][side]
        for key, value in chosen[side].items():
            field = {"pnlCny": "pnl", "annualized": "annualized_return"}.get(key, key)
            require(measured[field] == value, f"Reproduced account differs: {side} {key}")
    return dict(schemaVersion=1, comparison=CASE, years=2, start=result["start"], end=result["end"],
                selection="deepest_candidate_drawdown_among_target_reached_and_15pct_breached",
                eligibleTwoYearStarts=len(rows), matchingStarts=len(hits), capitalCny=str(capital), weights=weights,
                feeScenario=config["feeScenario"], rebalance=config["rebalance"], sessionCount=result["sessionCount"],
                sourceWindowsSha256=WINDOWS_SHA, summary=result["summary"], lines=result["lines"], orders=result["orders"])


def plot(replay, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, MaxNLocator, MultipleLocator, PercentFormatter

    require(not path.exists(), "Choose a new chart path")
    fig, (value, risk) = plt.subplots(2, 1, sharex=True, figsize=(6.5, 7.7),
                                      gridspec_kw={"height_ratios": [1.05, 1]})
    fig.subplots_adjust(left=.16, right=.96, top=.775, bottom=.12, hspace=.40)
    fig.patch.set_facecolor("white")
    ink, muted, tech, hsi = "#132639", "#4a6072", "#126789", "#b14e19"
    for panel in (value, risk):
        panel.set_axisbelow(True)
        panel.grid(axis="y", color="#dbe1e6", linewidth=.8)
        panel.spines[["top", "right", "left"]].set_visible(False)
        panel.spines["bottom"].set_color("#b1bcc5")
        panel.tick_params(colors=muted, labelsize=10, length=0, pad=4)
        panel.margins(x=0, y=.13)

    for side, label, color, style in (("candidate", "Hang Seng Tech", tech, "-"),
                                      ("reference", "Hang Seng Index", hsi, "--")):
        records = replay["lines"][side]
        dates = [date.fromisoformat(row["date"]) for row in records]
        value.plot(dates, [float(r["equity"]) for r in records], color=color, lw=1.8,
                   ls=style, label=label)
        risk.plot(dates, [float(r["drawdown"]) for r in records], color=color, lw=1.8, ls=style)
    value.set_title("Account equity (CNY)", loc="left", color=ink, fontsize=13, weight="semibold", pad=9)
    risk.set_title("Drawdown from running closing high", loc="left", color=ink, fontsize=13,
                   weight="semibold", pad=9)
    value.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y / 1000:g}k"))
    value.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    risk.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    risk.yaxis.set_major_locator(MultipleLocator(.05))
    risk.axhline(-.15, color="#566572", lw=1, ls=(0, (2, 2)))
    risk.text(.015, -.15, "15% drawdown", transform=risk.get_yaxis_transform(), fontsize=9,
              color=muted, va="bottom", bbox=dict(facecolor="white", edgecolor="none", pad=1))
    risk.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    risk.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    points = {r["date"]: r for r in replay["lines"]["candidate"]}
    episode = replay["summary"]["candidate"]
    for panel, key, field, label, offset, align in ((value, "peak", "equity", "Tech peak", (10, 4), "left"),
                                                    (risk, "trough", "drawdown", "Tech trough", (-5, 20), "right")):
        selected = points[episode[key]]
        x, y = date.fromisoformat(selected["date"]), float(selected[field])
        panel.scatter([x], [y], s=35, zorder=4, color=tech, edgecolor="white", linewidth=.8)
        suffix = "" if key == "peak" else f"  {y:.2%}"
        panel.annotate(f"{label}{suffix}\n{selected['date']}", xy=(x, y), xytext=offset,
                       ha=align, textcoords="offset points", color=ink, fontsize=9,
                       arrowprops=dict(arrowstyle="-", color=muted, lw=.7),
                       bbox=dict(facecolor="white", alpha=.92, pad=1.5, edgecolor="none"))
    fig.text(.07, .965, "Hang Seng Tech vs Hang Seng", fontsize=19, color=ink, weight="bold", va="top")
    fig.text(.07, .914, "50% equity ETF / 50% government bond ETF", fontsize=11, color=muted)
    fig.text(.07, .885, f"{replay['start']} to {replay['end']}  |  CNY 100,000 start", fontsize=10, color=muted)
    fig.legend(*value.get_legend_handles_labels(), loc="upper left", bbox_to_anchor=(.06, .869), ncol=2,
               frameon=False, fontsize=11, handlelength=2)
    fig.text(.07, .045, "Daily closing equity includes distributions and modeled trading costs.",
             color=muted, fontsize=9)
    fig.savefig(path, dpi=180, facecolor="white", metadata={"Title": "ETF portfolio equity and drawdown"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write example JSON to a new file")
    parser.add_argument("--plot", type=Path, help="render PNG to a new file")
    args = parser.parse_args()
    example = build()
    content = (json.dumps(example, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if args.output:
        with args.output.open("xb") as handle:
            handle.write(content)
    else:
        require((HERE / "example.json").read_bytes() == content, "Published example differs from replay")
    if args.plot:
        plot(example, args.plot)
    print(f"Verified {example['sessionCount']} closing observations per account.")
