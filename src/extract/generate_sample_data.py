"""Generate realistic dirty Phnom Penh rental listings and CADT student survey files.

Intentionally injects real-world Phnom Penh data quality issues documented in the
CADT Data Engineering & Data Visualization specs so every cleaning rule, imputation
step, deduplication rule, and IQR/Z-score outlier detector is exercised end-to-end:
  - Mixed USD and KHR price strings ("$450/month", "1,400,000 KHR", "Contact Agent", "-999")
  - Messy district abbreviations ("TK", "Toul Kork", "BKK 1", "7 Makara", "Prek Leap")
  - <5% missing critical locations (Rule 1 row deletion)
  - >60% empty optional column (Rule 2 column deletion)
  - Duplicate cross-posted broker listings (ROW_NUMBER deduplication)
  - Missing numeric rents/areas and furnishing statuses (Median/Mode imputation)
  - High-value luxury villa outliers ($3,500–$9,200/mo) and typo values
  - Emojis, HTML snippets, and dummy PII strings to test stripping/scrubbing
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path
from typing import Tuple

import numpy as np
import pandas as pd

from src.config import DATA_RAW_DIR, KHR_TO_USD_RATE, get_batch_dir

PORTALS = ["Khmer24", "Realestate.com.kh", "IPS Cambodia", "Harbor Property"]

MESSY_KHAN_SAMPLES = [
    ("Chroy Changvar", ["Chroy Changvar", "Prek Leap", "Chroy Changva", "  prek leap "]),
    ("Russey Keo", ["Russey Keo", "Russei Keo", "RK", "russey keo"]),
    ("Tuol Kouk", ["Tuol Kouk", "Toul Kork", "TK", "ToulKork", "toul kouk"]),
    ("Boeng Keng Kang", ["Boeng Keng Kang", "BKK1", "BKK 1", "Boeung Keng Kang", "BKK2"]),
    ("Chamkar Mon", ["Chamkar Mon", "Chamkarmon", "Tonle Bassac", "TTP"]),
    ("Daun Penh", ["Daun Penh", "Doun Penh", "Riverside"]),
    ("Prampir Makara", ["Prampir Makara", "7 Makara", "7M"]),
    ("Sen Sok", ["Sen Sok", "Sensok", "Phnom Penh Thmey"]),
    ("Mean Chey", ["Mean Chey", "Meanchey", "Stung Meanchey"]),
    ("Chbar Ampov", ["Chbar Ampov", "Chba Ampov"]),
    ("Prek Pnov", ["Prek Pnov", "Prek Phnov"]),
    ("Dangkao", ["Dangkao", "Dangkor"]),
    ("Pou Senchey", ["Pou Senchey", "Por Senchey", "Porsenchey"]),
    ("Kamboul", ["Kamboul", "Kambol"]),
]

# Baseline monthly rent (USD) and floor area (sqm) by property category
PROPERTY_PROFILES = {
    "Student Room": {"rent": (95, 230), "area": (16, 30), "beds": [0, 1]},
    "Studio/Apartment": {"rent": (240, 580), "area": (28, 65), "beds": [0, 1, 2]},
    "Condominium": {"rent": (420, 1450), "area": (40, 130), "beds": [1, 2, 3]},
    "Borey/House": {"rent": (550, 2200), "area": (90, 280), "beds": [2, 3, 4, 5]},
    "Shophouse": {"rent": (480, 1800), "area": (75, 220), "beds": [2, 3, 4]},
}

KHAN_PRICE_MULTIPLIER = {
    "Boeng Keng Kang": 1.45,
    "Daun Penh": 1.35,
    "Chamkar Mon": 1.30,
    "Tuol Kouk": 1.15,
    "Prampir Makara": 1.10,
    "Chroy Changvar": 0.92,
    "Sen Sok": 0.90,
    "Russey Keo": 0.82,
    "Chbar Ampov": 0.85,
    "Mean Chey": 0.80,
    "Prek Pnov": 0.72,
    "Dangkao": 0.72,
    "Pou Senchey": 0.70,
    "Kamboul": 0.65,
}

AMENITY_POOL = [
    "Free WiFi",
    "Aircon",
    "Parking",
    "24/7 Security",
    "Swimming Pool",
    "Gym",
    "Balcony",
    "Elevator",
    "Washing Machine",
    "Backup Generator",
]

FURNISHING_OPTIONS = ["Unfurnished", "Semi-Furnished", "Fully Furnished"]


def _format_dirty_price(rent_usd: float, rng: random.Random) -> str | None:
    roll = rng.random()
    if roll < 0.04:
        return rng.choice(["Contact Agent", "Negotiable", "-999", "N/A", ""])
    if roll < 0.22:
        khr = int(round(rent_usd * KHR_TO_USD_RATE / 10000.0) * 10000)
        return rng.choice([f"{khr:,} KHR/month", f"{khr} riel", f"KHR {khr:,}"])
    return rng.choice(
        [
            f"${rent_usd:,.0f}/month",
            f"{rent_usd:.0f} USD",
            f"$ {rent_usd:,.2f} / mo",
            f"{rent_usd:.0f}$",
        ]
    )


def generate_dirty_web_listings(
    n_rows: int = 360,
    batch_date: str | None = None,
    seed: int = 42,
) -> pd.DataFrame:
    """Create a realistic dirty Phnom Penh web listings DataFrame."""
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    ref_date = date.fromisoformat(batch_date) if batch_date else date.today()

    rows = []
    for i in range(n_rows):
        official_khan, messy_variants = rng.choice(MESSY_KHAN_SAMPLES)
        prop_type = rng.choices(
            list(PROPERTY_PROFILES.keys()),
            weights=[0.24, 0.30, 0.24, 0.14, 0.08],
            k=1,
        )[0]
        profile = PROPERTY_PROFILES[prop_type]
        mult = KHAN_PRICE_MULTIPLIER[official_khan]

        base_rent = rng.uniform(*profile["rent"]) * mult
        area = float(np_rng.uniform(*profile["area"]))
        bedrooms = rng.choice(profile["beds"])

        # Inject natural luxury villa outliers (~3%)
        if i % 35 == 0 and official_khan in {"Boeng Keng Kang", "Chamkar Mon", "Chroy Changvar"}:
            prop_type = "Borey/House"
            base_rent = rng.uniform(3600, 8800)
            area = rng.uniform(350, 950)
            bedrooms = rng.choice([4, 5, 6])

        # Inject <3% missing critical location rows (Rule 1)
        raw_loc = None if rng.random() < 0.02 else rng.choice(messy_variants)

        # Inject missing floor areas (~8%) and invalid codes
        if rng.random() < 0.08:
            raw_area = rng.choice(["", "N/A", "-999", None])
        else:
            raw_area = rng.choice([f"{area:.1f} sqm", f"{area:.0f} m2", f"{area:.1f}"])

        furnishing = None if rng.random() < 0.09 else rng.choice(FURNISHING_OPTIONS)
        chosen_amenities = rng.sample(AMENITY_POOL, k=rng.randint(2, 5))
        dirty_amenities = (
            f"<b>{', '.join(chosen_amenities)}</b> 🔥✨ "
            f"Call 012 345 678 or agent{i}@example.com"
        )
        post_date = ref_date - timedelta(days=rng.randint(0, 60))

        # >75% empty optional column (tests >60% column deletion rule)
        extra_contact = f"ref-{i}" if rng.random() < 0.15 else None

        rows.append(
            {
                "data_source": "Web_Listing",
                "source_portal": rng.choice(PORTALS),
                "raw_title": f"{prop_type} for Rent in {raw_loc or 'Phnom Penh'}",
                "raw_price": _format_dirty_price(base_rent, rng),
                "raw_location": raw_loc,
                "raw_property_type": prop_type,
                "raw_bedrooms": str(bedrooms),
                "raw_area_sqm": raw_area,
                "raw_furnishing": furnishing,
                "raw_listing_date": post_date.isoformat(),
                "raw_amenities": dirty_amenities,
                "raw_extra_contact": extra_contact,
                "image_url": f"https://cdn.example.kh/listings/{1000 + i}.jpg",
            }
        )

    # Inject ~8% duplicate cross-posted broker rows with slightly older dates
    dup_count = max(10, int(n_rows * 0.08))
    for j in range(dup_count):
        dup = dict(rows[j])
        dup["source_portal"] = rng.choice(PORTALS)
        orig_dt = date.fromisoformat(dup["raw_listing_date"])
        dup["raw_listing_date"] = (orig_dt - timedelta(days=2)).isoformat()
        rows.append(dup)

    return pd.DataFrame(rows)


def generate_student_survey_excel(
    output_path: Path,
    n_rows: int = 100,
    batch_date: str | None = None,
    seed: int = 99,
) -> pd.DataFrame:
    """Generate a realistic CADT student Google Form survey Excel export (with dummy PII to test stripping)."""
    rng = random.Random(seed)
    ref_date = date.fromisoformat(batch_date) if batch_date else date.today()

    # CADT students live heavily in northern Khans near Prek Leap / Chroy Changvar
    student_khans = [
        ("Chroy Changvar", ["Chroy Changvar", "Prek Leap", "CADT"]),
        ("Russey Keo", ["Russey Keo", "Russei Keo", "RK"]),
        ("Tuol Kouk", ["Tuol Kouk", "Toul Kork", "TK"]),
        ("Sen Sok", ["Sen Sok", "Sensok"]),
        ("Daun Penh", ["Daun Penh"]),
        ("Prek Pnov", ["Prek Pnov"]),
        ("Prampir Makara", ["7 Makara", "Prampir Makara"]),
    ]
    khan_weights = [0.34, 0.24, 0.16, 0.12, 0.06, 0.05, 0.03]

    rows = []
    for i in range(n_rows):
        official_khan, variants = rng.choices(student_khans, weights=khan_weights, k=1)[0]
        prop = rng.choices(
            ["Student Room", "Studio/Apartment", "Condominium"],
            weights=[0.62, 0.30, 0.08],
            k=1,
        )[0]
        if prop == "Student Room":
            rent = rng.uniform(75, 195)
            area = rng.uniform(14, 26)
            beds = 1
        elif prop == "Studio/Apartment":
            rent = rng.uniform(180, 340)
            area = rng.uniform(24, 48)
            beds = rng.choice([0, 1])
        else:
            rent = rng.uniform(300, 520)
            area = rng.uniform(35, 65)
            beds = rng.choice([1, 2])

        commute_base = {
            "Chroy Changvar": (5, 18),
            "Russey Keo": (12, 28),
            "Tuol Kouk": (22, 42),
            "Sen Sok": (25, 48),
            "Daun Penh": (20, 38),
            "Prek Pnov": (18, 35),
            "Prampir Makara": (25, 45),
        }[official_khan]

        chosen_amenities = rng.sample(["Free WiFi", "Aircon", "Parking", "24/7 Security", "Balcony"], k=rng.randint(2, 4))
        sub_date = ref_date - timedelta(days=rng.randint(0, 14))

        rows.append(
            {
                # Dummy PII columns that load_survey.py MUST strip before staging
                "student_name": f"Student Sample {i + 1}",
                "student_id": f"CADT-DS2-{2026000 + i}",
                "phone_number": f"096 {rng.randint(100, 999)} {rng.randint(1000, 9999)}",
                "email": f"student{i + 1}@student.cadt.edu.kh",
                # Analytical survey fields
                "khan_name": rng.choice(variants),
                "house_type": prop,
                "survey_rent": f"${rent:.0f}" if rng.random() > 0.2 else f"{int(rent * KHR_TO_USD_RATE):,} KHR",
                "room_dimension": "" if rng.random() < 0.1 else f"{area:.1f} sqm",
                "room_count": beds,
                "furnishing_status": None if rng.random() < 0.06 else rng.choice(FURNISHING_OPTIONS),
                "submitted_date": sub_date.isoformat(),
                "amenities_selected": ", ".join(chosen_amenities),
                "commute_minutes": round(rng.uniform(*commute_base), 1),
                "satisfaction_rating": rng.choices([2, 3, 4, 5], weights=[0.1, 0.3, 0.4, 0.2], k=1)[0],
                "optional_notes": None if rng.random() < 0.85 else "Close to campus",
            }
        )

    df = pd.DataFrame(rows)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(output_path, index=False)
    return df


def generate_all_sample_inputs(batch_date: str | None = None) -> Tuple[Path, Path]:
    """Generate both sample raw web listings CSV and sample Google Form Excel."""
    batch_dir = get_batch_dir(batch_date)
    web_path = batch_dir / "web_listings.csv"
    survey_xlsx_path = DATA_RAW_DIR / "student_survey_latest.xlsx"

    df_web = generate_dirty_web_listings(batch_date=batch_date)
    df_web.to_csv(web_path, index=False)

    generate_student_survey_excel(survey_xlsx_path, batch_date=batch_date)
    return web_path, survey_xlsx_path


if __name__ == "__main__":
    w_path, s_path = generate_all_sample_inputs()
    print(f"Generated sample web listings: {w_path}")
    print(f"Generated sample student survey Excel: {s_path}")
