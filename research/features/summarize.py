"""Вывести в CSV агрегаты пилота для сверки с отчётом. Никаких реплик и оценок."""

import csv
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent


def main():
    payload = json.loads(
        (HERE.parents[1] / "data/processed/S2-prep/pilot.json").read_text(
            encoding="utf-8"
        )
    )
    ids = [row["conversation_id"] for row in payload["rows"]]
    if ids != ["IB01", "IB02", "IB03", "IB04", "IB05"]:
        raise ValueError(
            "Ожидался полный результат из пяти уникальных разговоров InfoBay"
        )
    with (HERE / "feature_dictionary.csv").open(encoding="utf-8", newline="") as f:
        features = [
            r["feature_id"] for r in csv.DictReader(f) if r["status"] == "computed"
        ]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ["feature_id", "present", "missing", "minimum", "median", "maximum"]
    )
    for key in features:
        values = [
            r["values"][key] for r in payload["rows"] if r["values"][key] is not None
        ]
        summary = [min(values), median(values), max(values)] if values else ["", "", ""]
        writer.writerow([key, len(values), len(ids) - len(values), *summary])


if __name__ == "__main__":
    main()
