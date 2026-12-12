"""Read the original Dec 12 journal; test slow and unrelated completions separately."""
import argparse
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
from unittest.mock import patch

import previous_archive_gate as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    yesterday = gate.SCHEDULED - timedelta(days=1)
    ticket, ended, receipt = gate.service_evidence(yesterday)
    rows = gate.journal(yesterday)
    slow = deepcopy(rows)
    delayed = 16 * 60 * 1_000_000
    for row in slow:
        is_end = row.get("MESSAGE_ID") == gate.FINISHED and row.get("USER_INVOCATION_ID") == ticket["invocation"]
        is_receipt = row.get("_SYSTEMD_INVOCATION_ID") == ticket["invocation"] and row.get("MESSAGE", "").startswith('{"snapshot":')
        if is_end or is_receipt:
            row["__REALTIME_TIMESTAMP"] = str(int(row["__REALTIME_TIMESTAMP"]) + delayed)
    with patch.object(gate, "journal", return_value=slow):
        _, synthetic_end, same_receipt = gate.service_evidence(yesterday, ticket)
    assert synthetic_end == ended + timedelta(minutes=16) and same_receipt == receipt
    for row in slow:
        if row.get("MESSAGE_ID") == gate.FINISHED and row.get("USER_INVOCATION_ID") == ticket["invocation"]:
            row["USER_INVOCATION_ID"] = "0" * 32
    with patch.object(gate, "journal", return_value=slow):
        try:
            gate.service_evidence(yesterday, ticket)
        except ValueError as error:
            rejected = str(error)
        else:
            raise ValueError("An unrelated service completion was accepted")
    evidence = {
        "originalJournal": {"trigger": ticket, "finishedAtBeijing": ended.astimezone(yesterday.tzinfo).isoformat(),
                            "snapshot": receipt["snapshot"], "primaryPaths": receipt["files"],
                            "mirrorVerifiedPaths": receipt["mirror"]["result"]["verified_files"],
                            "mirrorReceiptSha256": receipt["mirror"]["receipt_sha256"]},
        "syntheticControls": {"sameInvocationEndAfter16ExtraMinutes": synthetic_end.astimezone(yesterday.tzinfo).isoformat(),
                              "otherInvocationRejected": rejected},
    }
    with args.out.open("x", encoding="utf8") as out:
        out.write(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()
