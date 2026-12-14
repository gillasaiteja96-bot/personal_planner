"""One-time migration from the old planner.db SQLite file to Firebase Firestore.

Usage:
  pip install firebase-admin
  python migrate_sqlite_to_firestore.py /path/to/planner.db /path/to/firebase-service-account.json

Run once only after taking a copy of the SQLite file. Existing Firestore documents
with the same IDs are overwritten with the same source records, making reruns safe
for the same SQLite source file.
"""
import sys, sqlite3, json
from pathlib import Path
import firebase_admin
from firebase_admin import credentials, firestore

if len(sys.argv) != 3:
    raise SystemExit(__doc__)
sqlite_path, service_json = map(Path, sys.argv[1:])
if not sqlite_path.is_file() or not service_json.is_file():
    raise SystemExit("Could not find the SQLite database or service-account JSON file.")

cred = credentials.Certificate(json.loads(service_json.read_text(encoding="utf-8")))
firebase_admin.initialize_app(cred)
db = firestore.client()
conn = sqlite3.connect(str(sqlite_path))
conn.row_factory = sqlite3.Row
users = conn.execute("SELECT * FROM users").fetchall()
old_to_new = {}
for u in users:
    uid = u["username"].strip().casefold()
    old_to_new[u["id"]] = uid
    db.collection("users").document(uid).set({
        "username": u["username"],
        "password_hash": u["password_hash"],
        "password_salt": u["password_salt"],
        "created_at": u["created_at"],
        "migrated_from_sqlite": True,
    })

count = {"users": len(users), "daily_notes": 0, "weekly_notes": 0, "expenses": 0}
for table, collection, id_col in [
    ("daily_notes", "daily_notes", "note_date"),
    ("weekly_notes", "weekly_notes", "week_start"),
    ("expenses", "expenses", "expense_date"),
]:
    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
    batch = db.batch()
    pending = 0
    for row in rows:
        data = dict(row)
        old_user_id = data.pop("user_id")
        uid = old_to_new.get(old_user_id)
        if not uid:
            continue
        old_id = str(data.pop("id"))
        ref = db.collection("users").document(uid).collection(collection).document(old_id)
        batch.set(ref, data)
        pending += 1
        count[collection] += 1
        if pending >= 400:
            batch.commit()
            batch = db.batch()
            pending = 0
    if pending:
        batch.commit()
conn.close()
print("Migration finished:", count)
print("Verify logins, notes, weekly notes and expenses in the Firestore app before deleting the SQLite copy.")
