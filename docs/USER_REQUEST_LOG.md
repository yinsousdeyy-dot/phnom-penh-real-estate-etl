# User Request & Decision Log

> **Rule for this repository:** Every request, instruction, or decision from the project owner must be recorded here with the date, exact request summary, actions taken, and current status. Keep the English simple and clear so all teammates and lecturers can follow it easily.

---

## Entry 001 — 2026-12-17: Draft System Maintenance Plan

- **User said:** *"1. maintaining system and its system here properly. jsut draft for me first"*
- **Intent:** Audit the whole repository and runtime stack (Git, ETL, SQL, RBAC, Docker/Airflow, Ubuntu/Hadoop/Hive, dashboard, tests, and data snapshot) and provide a plain-English maintenance draft **before** editing any files.
- **Key findings shared in draft:**
  - `pytest` passed (52 tests), including 2 untracked test files.
  - Commit `c8e4eb8` left Hadoop/Hive code half-committed (missing `sql/05_hive_datalake.hql`, DAG changes, `setup_env.py`, and tests); 3 modified and 6 untracked items remained, plus unused local branch `s`.
  - Found real bugs in ETL/SQL (aborted-transaction view refresh fallback, non-atomic staging load, `Shophouse` misclassification, USD/KHR `>= 50,000` edge case, missing Khmer24 `"For Sale"` filter, Khmer amenity stripping, backfill date priority, `generate_if_missing=True` in survey loader, SQL `%.2f%%` format typo, missing unique index on `mart.vw_property_type_summary`).
  - Found RBAC gap (all 5 Python callers used `role="admin"` and `sql/00_init_roles.sql` had hardcoded `change_me_*` passwords).
  - Found Docker/Airflow/Ubuntu/Hadoop/Hive gaps (no Hive client in Docker Airflow, Hive 3.1.3 + Java 11 mismatch, no auto-restart after VM reboot, unconfigured `email_on_failure`, missing task timeouts).
  - Saved Power BI snapshot (`2026-11-30`) was 17 days old with 132 rows, 13/14 Khans (`Prek Pnov` missing), `IPS Cambodia = 0`, `Shophouse = 0`.
- **Action taken:** Read-only audit completed; draft presented in chat. Zero files modified on that turn.
- **Status:** Done (approved by user in Entry 002).

---

## Entry 002 — 2026-12-17: Approve Guide + Apply Fixes + Performance & Reliability + Record Requests

- **User said:**
  1. *"Goal of this draft: Do you want me to save this as a permanent team guide (e.g., docs/MAINTENANCE.md), start applying the fixes in the repo, or both? my answer is YES"*
  2. *"next step is to also think about (Performance & efficiency, Reliability & availability)"*
  3. *"what i say must be recorded in docs folder too."*
- **Decisions & Actions:**
  - Save permanent maintenance guide in [`docs/MAINTENANCE.md`](./MAINTENANCE.md).
  - Save permanent performance & reliability guide in [`docs/PERFORMANCE_AND_RELIABILITY.md`](./PERFORMANCE_AND_RELIABILITY.md).
  - Create and maintain this log in [`docs/USER_REQUEST_LOG.md`](./USER_REQUEST_LOG.md) to record every user instruction and decision.
  - Move the 3 course planning docs from `src/` into `docs/` and update [`README.md`](../README.md).
  - Leave the newly added root file `powerbi.md` untouched unless the user asks to move or edit it.
  - Apply Steps A–D from the approved draft (repo hygiene & CI, core ETL/SQL/data-quality bug fixes, RBAC enforcement & role-sync script, Docker/Airflow/Ubuntu/Hadoop/Hive operational hardening).
  - Also apply practical **Performance & efficiency** and **Reliability & availability** improvements across the scraper, database loaders, atomic CSV writer, WebHDFS client, Docker/Airflow, Ubuntu scripts, backup script, and Streamlit dashboard.
  - Add automated unit tests covering the new fixes and re-run `python -m pytest -q`.
  - Organize local Git commits cleanly without pushing to `origin/main` and without rewriting already-pushed history (`c8e4eb8`).
- **Status:** Done (verified: Python `compileall` passed, `69/69` `pytest` passed, YAML validated, all `.sh` files verified LF-only, `0` false positives against the current `2026-11-30` snapshot; see commits on `main`).
