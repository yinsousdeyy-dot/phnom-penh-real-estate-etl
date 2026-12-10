"""Hadoop Streaming (YARN MapReduce) mapper & reducer for Phnom Penh district summaries.

Uses only the Python standard library so it runs cleanly on any Ubuntu Server /
Hadoop YARN NodeManager container without extra pip packages.

Usage on Ubuntu Server via Hadoop Streaming:
  hadoop jar $HADOOP_HOME/share/hadoop/tools/lib/hadoop-streaming-*.jar \
    -files src/transform/yarn_district_summary.py \
    -input /phnom_penh/silver/dt=2026-12-08/clean_rental_listings.csv \
    -output /phnom_penh/gold/yarn_district_summary/dt=2026-12-08 \
    -mapper "python3 yarn_district_summary.py --role mapper" \
    -reducer "python3 yarn_district_summary.py --role reducer"
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from typing import Iterable, Iterator, List, Tuple


def map_lines(lines: Iterable[str]) -> Iterator[str]:
    """Parse cleaned rental listing CSV lines and emit `district_khan\\trent|area|ppsqm|outlier`."""
    reader = csv.reader(lines)
    col_idx = {
        "district_khan": None,
        "monthly_rent_usd": None,
        "area_sqm": None,
        "price_per_sqm": None,
        "is_outlier": None,
    }

    for row in reader:
        if not row:
            continue

        # Detect header row dynamically (works even across split files)
        if "district_khan" in row and "monthly_rent_usd" in row:
            for name in col_idx:
                col_idx[name] = row.index(name) if name in row else None
            continue

        # Fallback positional mapping if split chunk has no header row
        khan_i = col_idx["district_khan"] if col_idx["district_khan"] is not None else 3
        rent_i = col_idx["monthly_rent_usd"] if col_idx["monthly_rent_usd"] is not None else 5
        area_i = col_idx["area_sqm"] if col_idx["area_sqm"] is not None else 6
        ppsqm_i = col_idx["price_per_sqm"] if col_idx["price_per_sqm"] is not None else 18
        out_i = col_idx["is_outlier"] if col_idx["is_outlier"] is not None else 16

        if max(khan_i, rent_i, area_i) >= len(row):
            continue

        khan = row[khan_i].strip()
        if not khan or khan == "district_khan":
            continue

        try:
            rent = float(row[rent_i])
            area = float(row[area_i])
            ppsqm = float(row[ppsqm_i]) if ppsqm_i < len(row) and row[ppsqm_i] else (rent / area if area > 0 else 0.0)
        except (ValueError, ZeroDivisionError):
            continue

        is_out = 1 if (out_i < len(row) and row[out_i].strip().lower() in {"true", "1", "yes"}) else 0
        yield f"{khan}\t{rent:.2f}|{area:.2f}|{ppsqm:.2f}|{is_out}"


def _emit_summary(khan: str, values: List[Tuple[float, float, float, int]]) -> str:
    rents = [v[0] for v in values]
    areas = [v[1] for v in values]
    ppsqms = [v[2] for v in values]
    outliers = sum(v[3] for v in values)
    total = len(values)
    typical = total - outliers
    avg_rent = sum(rents) / total
    med_rent = statistics.median(rents)
    avg_area = sum(areas) / total
    avg_ppsqm = sum(ppsqms) / total
    return (
        f"{khan},{total},{typical},{outliers},"
        f"{avg_rent:.2f},{med_rent:.2f},{avg_area:.2f},{avg_ppsqm:.2f}"
    )


def reduce_lines(lines: Iterable[str]) -> Iterator[str]:
    """Aggregate sorted mapper lines per Khan into CSV summary rows."""
    current_khan: str | None = None
    bucket: List[Tuple[float, float, float, int]] = []

    for raw in lines:
        line = raw.strip()
        if not line or "\t" not in line:
            continue
        khan, payload = line.split("\t", 1)
        parts = payload.split("|")
        if len(parts) != 4:
            continue
        try:
            record = (float(parts[0]), float(parts[1]), float(parts[2]), int(parts[3]))
        except ValueError:
            continue

        if current_khan is not None and khan != current_khan:
            yield _emit_summary(current_khan, bucket)
            bucket = []

        current_khan = khan
        bucket.append(record)

    if current_khan is not None and bucket:
        yield _emit_summary(current_khan, bucket)


def main() -> None:
    parser = argparse.ArgumentParser(description="Hadoop Streaming mapper/reducer for Phnom Penh rentals.")
    parser.add_argument("--role", choices=["mapper", "reducer"], required=True)
    args = parser.parse_args()

    out_iter = map_lines(sys.stdin) if args.role == "mapper" else reduce_lines(sys.stdin)
    for out_line in out_iter:
        sys.stdout.write(out_line + "\n")


if __name__ == "__main__":
    main()
