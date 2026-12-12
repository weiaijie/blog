"""Measure time below capital and the running peak on the seven archived paired windows."""
import argparse
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
INDEX_SHA = "49ddcbe90ac8680dcd91fc7f6212d76af1601a39151cbb99fb656dc5defdbc8b"
SHARED = run_path(str(HERE.parent / "2026-12-12-pilot-pairs-workbench" / "underwater.py"))


def duration_report():
    checked = SHARED["verified_json"]
    index = checked(HERE / "replays/index.json", INDEX_SHA)
    results = []
    for case, periods in index["windows"].items():
        for years, available in periods.items():
            if available is None:
                results.append(dict(case=case, years=int(years), status="insufficient_mature_windows"))
                continue
            link = available["latest"]
            replay = checked(PROJECT / link["path"], link["sha256"])
            candidate, reference = (replay["lines"][side] for side in ("candidate", "reference"))
            dates = [row["date"] for row in candidate]
            if (dates != [row["date"] for row in reference]
                    or (dates[0], dates[-1]) != (link["start"], link["end"])
                    or replay["comparison"] != case or int(replay["duration"]) != int(years)):
                raise ValueError(f"Paired calendar or identity differs for {case} {years}")
            results.append(dict(case=case, years=int(years), status="mature",
                                start=dates[0], end=dates[-1], source=link,
                                candidate=SHARED["account"](candidate),
                                reference=SHARED["account"](reference)))
    return dict(through=index["through"], sourceIndexSha256=INDEX_SHA, windows=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="write the derived report to a new file")
    args = parser.parse_args()
    content = (json.dumps(duration_report(), ensure_ascii=False, indent=2) + "\n").encode()
    if args.write:
        with args.write.open("xb") as target:
            target.write(content)
    elif content != (HERE / "holding-duration.json").read_bytes():
        raise SystemExit("Derived results differ from the archived report")
    else:
        print("All archived holding-duration results match.")