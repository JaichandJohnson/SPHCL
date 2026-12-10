"""Preview or migrate confirmed institution aliases in a LOCAL MDS LIMS database.

DEFAULT IS READ-ONLY. No patient names, results, lab numbers or registration
dates are changed. An apply run first creates a full mongodump archive and
stops if backup/verification fails.

Run from the backend directory with its configured .env and MongoDB Database Tools:
    py normalize_institutions.py
    py normalize_institutions.py --apply --confirm NORMALIZE_INSTITUTIONS

Stop the MDS LIMS frontend/backend writes (maintenance window) before --apply.
Do not target production Atlas unless explicitly approved and separately backed up.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from dotenv import load_dotenv
from pymongo import MongoClient

from institution_names import canonical_institution, institution_key, CANONICAL_NAMES


def plan(db):
    records = []
    institutions = []
    record_variants = Counter()
    master_variants = Counter()
    for doc in db.records.find(
        {"requesting_institution": {"$exists": True, "$ne": None}},
        {"_id": 1, "requesting_institution": 1, "updated_at": 1},
    ):
        old = doc.get("requesting_institution")
        new = canonical_institution(old)
        if old != new:
            records.append((doc, old, new))
            record_variants[(str(old), new)] += 1
    for doc in db.institutions.find({}, {"_id": 1, "value": 1, "value_lower": 1}):
        old = doc.get("value")
        new = canonical_institution(old)
        if old != new or (
            new in CANONICAL_NAMES and doc.get("value_lower") != new.casefold()
        ):
            institutions.append((doc, old, new))
            master_variants[(str(old), new)] += 1
    return records, institutions, record_variants, master_variants


def show_plan(db, records, institutions, record_variants, master_variants):
    print("Database:", db.name)
    print("Patient records requiring institution-name update:", len(records))
    for (old, new), count in sorted(record_variants.items()):
        print(f"  {old!r} -> {new!r}: {count}")
    print("Institution Master entries requiring cleanup:", len(institutions))
    for (old, new), count in sorted(master_variants.items()):
        print(f"  {old!r} -> {new!r}: {count}")
    print("Other institution names are NOT changed.")
    print("SAT Hospital and Women and Children Hospital, Thycaud remain separate.")


def backup(mongo_uri, db_name, backup_dir):
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = backup_dir / f"{db_name}_before_institution_cleanup_{stamp}.archive.gz"
    # MongoDB Database Tools (mongodump) must be installed. Stop on any failure.
    try:
        result = subprocess.run(
            ["mongodump", "--uri", mongo_uri, "--db", db_name,
             "--archive=" + str(archive), "--gzip"],
            capture_output=True, text=True, timeout=600, check=False,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError("Backup failed: check MongoDB Database Tools installation") from e
    if result.returncode != 0 or not archive.is_file() or archive.stat().st_size < 100:
        raise RuntimeError("mongodump failed or archive missing/empty: " + result.stderr[-1200:])
    # Validate archive contents without restoring to the live database.
    verification = subprocess.run(
        ["mongorestore", "--archive=" + str(archive), "--gzip",
         "--dryRun", "--nsInclude=" + db_name + ".*"],
        capture_output=True, text=True, timeout=600, check=False,
    )
    if verification.returncode != 0:
        raise RuntimeError(
            "Backup archive validation failed: " + verification.stderr[-1200:]
        )
    print("Full database backup verified:", archive)
    return archive


def apply(db, records, institutions):
    changed_records = 0
    conflicts = 0
    for doc, old, new in records:
        selector = {"_id": doc["_id"], "requesting_institution": old}
        if "updated_at" in doc:
            selector["updated_at"] = doc["updated_at"]
        outcome = db.records.update_one(
            selector, {"$set": {"requesting_institution": new}}
        )
        changed_records += outcome.modified_count
        conflicts += outcome.matched_count != 1
    # Institution Master stores autocomplete suggestions only. Remove duplicate
    # alias documents once the canonical choice has been created.
    changed_master = 0
    affected = set(new for _, _, new in institutions if new in CANONICAL_NAMES)
    for canonical in sorted(affected):
        db.institutions.update_one(
            {"value_lower": canonical.casefold()},
            {"$setOnInsert": {
                "value": canonical, "value_lower": canonical.casefold(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }},
            upsert=True,
        )
    for doc, old, new in institutions:
        if new not in CANONICAL_NAMES or old == new:
            # Do not remove unknown names or canonical entries.
            continue
        if db.institutions.delete_one({"_id": doc["_id"], "value": old}).deleted_count:
            changed_master += 1
        else:
            conflicts += 1
    return changed_records, changed_master, conflicts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true", help="Apply after creating and verifying full database backup")
    p.add_argument("--confirm", default="", help="Must be NORMALIZE_INSTITUTIONS for writes")
    p.add_argument("--backup-dir", default="institution_cleanup_backups")
    p.add_argument("--allow-remote", action="store_true",
                   help="Explicit acknowledgement that database target is not localhost")
    args = p.parse_args()

    load_dotenv(Path(__file__).with_name(".env"))
    mongo_uri = os.environ.get("MONGO_URL")
    database = os.environ.get("DB_NAME")
    if not mongo_uri or not database:
        raise SystemExit("MONGO_URL and DB_NAME are required in the backend .env")
    if args.apply and args.confirm != "NORMALIZE_INSTITUTIONS":
        raise SystemExit("Refusing writes: pass --confirm NORMALIZE_INSTITUTIONS")
    if args.apply and not args.allow_remote and not any(
        host in mongo_uri.lower() for host in ("localhost", "127.0.0.1")
    ):
        raise SystemExit("Refusing to update remote DB without --allow-remote")

    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=10000)
    db = client[database]
    db.command("ping")
    records, institutions, variants, master_variants = plan(db)
    show_plan(db, records, institutions, variants, master_variants)
    if not args.apply:
        print("PREVIEW ONLY: no data changed. Review aliases and counts.")
        return
    if not records and not institutions:
        print("No changes necessary.")
        return

    backup(mongo_uri, database, Path(args.backup_dir).resolve())
    changed, removed, conflicts = apply(db, records, institutions)
    print("Records updated:", changed)
    print("Duplicate Institution Master aliases removed:", removed)
    print("Concurrent changes skipped:", conflicts)
    remaining = plan(db)
    print("Remaining institution aliases:", len(remaining[0]))
    print("Remaining master corrections:", len(remaining[1]))
    if conflicts or remaining[0] or remaining[1]:
        raise SystemExit("Review skipped/unresolved rows before any retry. Backup retained.")


if __name__ == "__main__":
    main()
