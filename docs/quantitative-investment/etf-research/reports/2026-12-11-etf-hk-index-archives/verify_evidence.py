"""Check archived Hang Seng factsheet bytes and distinguish crawl and weight dates."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader


REPORT_DIR = Path(__file__).resolve().parent


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def main() -> None:
    audit = json.loads((REPORT_DIR / "index-archive-audit.json").read_text(encoding="utf-8"))
    requests = json.loads((REPORT_DIR / "requests.json").read_text(encoding="utf-8"))
    by_name = {}
    for request in requests:
        name = request["name"]
        require(name not in by_name, f"Duplicate request name: {name}")
        by_name[name] = request
        body = (REPORT_DIR / request["body"]).read_bytes()
        require(
            len(body) == request["size"] and sha256(body).hexdigest() == request["sha256"],
            f"Response does not match receipt: {name}",
        )

    target = audit["targetWeightDate"]
    results = audit["indexResults"]
    require({row["indexCode"] for row in results} == {"HSI", "HSTECH"}, "Unexpected index codes")
    require(audit["qualifiedIndexes"] == 0, "A different weight date cannot qualify")
    for row in results:
        require(
            row["weightDate"] == target and row["status"] == "unknown"
            and row["constituents"] is None and row["firstPublishedAt"] is None,
            f"Target date unexpectedly marked available: {row['indexCode']}",
        )
        rejected = row["rejectedSource"]
        replay = by_name[rejected["request"]]
        availability = by_name[rejected["availabilityRequest"]]
        matches = json.loads((REPORT_DIR / availability["body"]).read_bytes())
        capture = matches["archived_snapshots"]["closest"]
        capture_timestamp = datetime.fromisoformat(rejected["archiveCapturedAt"]).strftime("%Y%m%d%H%M%S")
        require(capture["available"] and capture["timestamp"] == capture_timestamp, "Archive capture time differs")
        expected_replay = f"https://web.archive.org/web/{capture_timestamp}id_/{matches['url']}"
        require(replay["url"] == expected_replay and replay["status"] == 200, "Archive replay URL differs")

        pdf = PdfReader(REPORT_DIR / replay["body"])
        first = pdf.pages[0].extract_text()
        second = pdf.pages[1].extract_text()
        pdf_weight_date = datetime.strptime(rejected["pdfDateField"], "%d %b %Y").date().isoformat()
        require(
            first.splitlines()[0] == row["title"] and f"All data as at {rejected['pdfDateField']}" in first,
            f"PDF title or weight date differs: {row['indexCode']}",
        )
        require(
            rejected["constituentHeading"] in second and "Weighting (%)" in second,
            f"PDF has no constituent weight table: {row['indexCode']}",
        )
        require(
            pdf_weight_date == rejected["observedWeightDate"] and pdf_weight_date != target
            and rejected["reason"] == "different_weight_date",
            f"PDF disposition differs: {row['indexCode']}",
        )
        print(f"{row['indexCode']}: captured {rejected['archiveCapturedAt']}, weights {pdf_weight_date}")

    exact_checks = [r for r in requests if r["kind"] == "archive_cdx_exact"]
    require(len(exact_checks) == 6, "Missing precise archive queries")
    for request in exact_checks:
        query = parse_qs(urlsplit(request["url"]).query)
        require(
            query["from"] == ["20261001"] and query["to"] == ["20261107"]
            and query["filter"] == ["statuscode:200"] and request["status"] == 200
            and json.loads((REPORT_DIR / request["body"]).read_bytes()) == [],
            f"Unexpected archive search result: {request['name']}",
        )
    print(f"Verified {len(requests)} response hashes, two PDF dates, and six empty exact archive searches.")


if __name__ == "__main__":
    main()
