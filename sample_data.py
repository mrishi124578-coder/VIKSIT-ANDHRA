"""Clearly fictional sample complaints for Viksit Andhra hackathon demos.

Run manually with:
    python sample_data.py
Or use the "Load fictional samples" button on the password-protected Dashboard.
All entries are idempotent and clearly marked as fictional demo data.
"""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from dotenv import load_dotenv
from ai_service import CATS

load_dotenv()

SAMPLES = [
    {
        "cid": "VA-20261220-DEMO01",
        "token": "sample-demo-01",
        "description": "[FICTIONAL SAMPLE] Large pothole on main road near bus stop causing traffic slowdown.",
        "category": "roads",
        "language": "en",
        "location": "MVP Colony, Visakhapatnam (Fictional Sample)",
        "lat": 17.7448,
        "lng": 83.3372,
        "priority": "High",
        "status": "In Progress",
        "remarks": "FICTIONAL DEMO: Sample road patch team assigned.",
        "days_ago": 6,
    },
    {
        "cid": "VA-20261221-DEMO02",
        "token": "sample-demo-02",
        "description": "[FICTIONAL SAMPLE] మా వీధిలో తాగునీటి పైప్ లీక్ అవుతోంది. (Drinking water pipe leaking.)",
        "category": "water",
        "language": "te",
        "location": "Benz Circle, Vijayawada (Fictional Sample)",
        "lat": 16.4971,
        "lng": 80.6534,
        "priority": "High",
        "status": "Under Review",
        "remarks": "FICTIONAL DEMO: Sample inspection scheduled.",
        "days_ago": 4,
    },
    {
        "cid": "VA-20261222-DEMO03",
        "token": "sample-demo-03",
        "description": "[FICTIONAL SAMPLE] Drainage overflow near market entrance after evening rain.",
        "category": "drainage",
        "language": "en",
        "location": "Brodipet, Guntur (Fictional Sample)",
        "lat": 16.3007,
        "lng": 80.4310,
        "priority": "Medium",
        "status": "Forwarded to Demo Department",
        "remarks": "FICTIONAL DEMO: Forwarded in prototype workflow.",
        "days_ago": 3,
    },
    {
        "cid": "VA-20261223-DEMO04",
        "token": "sample-demo-04",
        "description": "[FICTIONAL SAMPLE] చెత్త డబ్బా నిండిపోయింది, రెండు రోజులుగా సేకరించలేదు. (Overflowing garbage bin.)",
        "category": "garbage",
        "language": "te",
        "location": "Alipiri Road, Tirupati (Fictional Sample)",
        "lat": 13.6502,
        "lng": 79.4060,
        "priority": "Medium",
        "status": "Resolved",
        "remarks": "FICTIONAL DEMO: Sample cleanup completed.",
        "days_ago": 8,
    },
    {
        "cid": "VA-20261224-DEMO05",
        "token": "sample-demo-05",
        "description": "[FICTIONAL SAMPLE] Three streetlights are not working near the park walkway.",
        "category": "streetlight",
        "language": "en",
        "location": "Bhanugudi Junction, Kakinada (Fictional Sample)",
        "lat": 16.9688,
        "lng": 82.2381,
        "priority": "Low",
        "status": "Under Review",
        "remarks": "FICTIONAL DEMO: Sample electrical check queued.",
        "days_ago": 2,
    },
    {
        "cid": "VA-20261225-DEMO06",
        "token": "sample-demo-06",
        "description": "[FICTIONAL SAMPLE] Sparks observed from a roadside electric junction box — urgent demo alert.",
        "category": "electricity",
        "language": "en",
        "location": "Trunk Road, Nellore (Fictional Sample)",
        "lat": 14.4426,
        "lng": 79.9865,
        "priority": "Urgent",
        "status": "In Progress",
        "remarks": "FICTIONAL DEMO: Emergency sample alert logged (real emergencies: call 112).",
        "days_ago": 1,
    },
]


def ensure_sample_column(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(complaints)").fetchall()}
    if "is_sample" not in cols:
        conn.execute("ALTER TABLE complaints ADD COLUMN is_sample INTEGER DEFAULT 0")


def seed_samples(db_path=None):
    """Insert clearly fictional sample complaints idempotently. Returns number added."""
    target = db_path or os.getenv("DB_PATH", "viksit.db")
    added = 0
    now = datetime.now()
    with closing(sqlite3.connect(target)) as conn, conn:
        ensure_sample_column(conn)
        for item in SAMPLES:
            exists = conn.execute("SELECT 1 FROM complaints WHERE cid=?", (item["cid"],)).fetchone()
            if exists:
                continue
            created_dt = now - timedelta(days=item["days_ago"])
            dept, base_days, _ = CATS[item["category"]]
            pri = item["priority"]
            due_days = 1 if pri == "Urgent" else max(1, base_days // 2) if pri == "High" else base_days
            created = created_dt.isoformat(timespec="seconds")
            updated = (created_dt + timedelta(hours=6)).isoformat(timespec="seconds")
            due = f"{created_dt + timedelta(days=due_days):%Y-%m-%d}"
            conn.execute(
                """INSERT INTO complaints(
                    cid, token, description, category, department, language,
                    location, lat, lng, priority, status, created, due, updated, remarks, is_sample
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (
                    item["cid"], item["token"], item["description"], item["category"], dept,
                    item["language"], item["location"], item["lat"], item["lng"],
                    pri, item["status"], created, due, updated, item["remarks"],
                ),
            )
            conn.execute("INSERT INTO history(cid,status,remarks,at) VALUES(?,?,?,?)",
                         (item["cid"], "Registered", "FICTIONAL DEMO sample entry", created))
            conn.execute("INSERT INTO history(cid,status,remarks,at) VALUES(?,?,?,?)",
                         (item["cid"], "Forwarded to Demo Department", "", created))
            if item["status"] != "Forwarded to Demo Department":
                conn.execute("INSERT INTO history(cid,status,remarks,at) VALUES(?,?,?,?)",
                             (item["cid"], item["status"], item["remarks"], updated))
            added += 1
    return added


if __name__ == "__main__":
    count = seed_samples()
    print(f"Loaded {count} new fictional sample complaint(s).")
