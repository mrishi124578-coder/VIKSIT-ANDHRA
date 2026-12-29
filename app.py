import hmac, os, secrets, sqlite3, requests
from datetime import datetime, timedelta
from contextlib import closing
from urllib.parse import unquote
from flask import Flask, jsonify, render_template, request
from dotenv import load_dotenv
from ai_service import CATS, analyse, has_gemini_key, parse_correction, transcribe_audio
from sample_data import ensure_sample_column, seed_samples

load_dotenv()
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
DB = os.getenv("DB_PATH", "viksit.db")
STATUSES = ["Registered", "Forwarded to Demo Department", "Under Review", "In Progress", "Resolved"]

def q(sql, args=()):
    with closing(sqlite3.connect(DB)) as c, c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, args).fetchall()]

q("""CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY, cid TEXT UNIQUE, token TEXT UNIQUE,
 description TEXT, category TEXT, department TEXT, language TEXT, location TEXT, lat REAL, lng REAL,
 priority TEXT, status TEXT, created TEXT, due TEXT, updated TEXT, remarks TEXT DEFAULT '', is_sample INTEGER DEFAULT 0)""")
q("CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, cid TEXT, status TEXT, remarks TEXT, at TEXT)")
with closing(sqlite3.connect(DB)) as _c, _c:
    ensure_sample_column(_c)

def err(msg, code=400): return jsonify(error=msg), code
def body():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}
def admin(): return hmac.compare_digest(unquote(request.headers.get("X-Admin-Password", "")).encode(),
                                        (os.getenv("ADMIN_PASSWORD") or secrets.token_hex()).encode())
def one(cid):
    rows = q("SELECT * FROM complaints WHERE cid=?", (cid.upper(),))
    if not rows: return None
    c = rows[0]; c.pop("token")
    c["history"] = q("SELECT status,remarks,at FROM history WHERE cid=? ORDER BY id", (c["cid"],))
    return c

@app.get("/")
def home(): return render_template("index.html", page="home")

@app.get("/track")
def track_page(): return render_template("track.html", page="track")

@app.get("/dashboard")
def dashboard_page():
    depts = [v[0] for v in CATS.values()]
    return render_template("dashboard.html", page="dashboard", departments=depts, statuses=STATUSES)

@app.get("/about")
def about_page(): return render_template("about.html", page="about")

@app.get("/api/config")
def app_config():
    return jsonify(gemini_enabled=has_gemini_key())

_GEO_CACHE = {}

@app.get("/api/geocode")
def geocode():
    query = str(request.args.get("q", "")).strip()[:200]
    if not query:
        return err("Location query is required.")
    key = query.lower()
    if key in _GEO_CACHE:
        return jsonify(_GEO_CACHE[key])

    headers = {"User-Agent": "ViksitAndhraHackathonDemo/1.0 (civic-voice-prototype)"}
    attempts = [query] if "india" in key or "andhra" in key else [f"{query}, Andhra Pradesh, India", f"{query}, India"]
    try:
        for attempt in attempts:
            r = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": attempt, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
                headers=headers,
                timeout=10,
            )
            r.raise_for_status()
            items = r.json()
            if isinstance(items, list) and items:
                top = items[0]
                res = {
                    "found": True,
                    "lat": float(top["lat"]),
                    "lng": float(top["lon"]),
                    "display_name": str(top.get("display_name") or query)[:240],
                }
                if len(_GEO_CACHE) < 200:
                    _GEO_CACHE[key] = res
                return jsonify(res)
        return jsonify(found=False)
    except Exception:
        return jsonify(found=False, error="Map search temporarily unavailable."), 502

@app.post("/api/transcribe")
def transcribe():
    if not has_gemini_key():
        return jsonify(error="Gemini API key not configured. Using browser speech recognition.", fallback=True), 503
    audio_file = request.files.get("audio")
    if not audio_file:
        return err("No audio file uploaded.")
    raw = audio_file.read()
    try:
        res = transcribe_audio(raw, audio_file.mimetype or "audio/webm")
        return jsonify(res)
    except ValueError as e:
        return err(str(e), 400)
    except Exception:
        return jsonify(error="Audio transcription unavailable. Please try again or type.", fallback=True), 502

@app.post("/api/chat")
def chat():
    d = body()
    text = str(d.get("text", "")).strip()[:1000]
    raw_lang = d.get("language", "auto")
    lang = raw_lang if raw_lang in ("auto", "en", "te") else "auto"
    if not text: return err("Please describe the problem.")
    a = analyse(text, lang=lang)
    return jsonify({**a, "department": CATS[a["category"]][0]})

@app.post("/api/correct")
def correct():
    d = body()
    text = str(d.get("text", "")).strip()[:1000]
    raw_lang = d.get("language", "auto")
    lang = raw_lang if raw_lang in ("auto", "en", "te") else "auto"
    if not text: return err("Please say or type what you want to change.")
    draft = d.get("draft") if isinstance(d.get("draft"), dict) else {}
    res = parse_correction(text, draft, lang=lang)
    cat = res["updates"].get("category")
    if cat in CATS:
        res["department"] = CATS[cat][0]
    return jsonify(res)

def similar(cat, loc, lat, lng):
    loc = (loc or "").strip()
    clauses, args = [], [cat]
    if loc:
        clauses.append("lower(location)=lower(?)")
        args.append(loc)
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        clauses.append("(lat IS NOT NULL AND lng IS NOT NULL AND abs(lat-?)<0.003 AND abs(lng-?)<0.003)")
        args.extend([lat, lng])
    if not clauses:
        return []
    return [r["cid"] for r in q(
        f"SELECT cid FROM complaints WHERE category=? AND status!='Resolved' AND ({' OR '.join(clauses)})",
        tuple(args),
    )]

@app.post("/api/duplicates")
def duplicates():
    d = body()
    return jsonify(ids=similar(str(d.get("category")), str(d.get("location", "")),
                               d.get("lat") if isinstance(d.get("lat"), (int, float)) else None,
                               d.get("lng") if isinstance(d.get("lng"), (int, float)) else None))

@app.post("/api/complaints")
def register():
    d = body()
    desc, loc, token = (str(d.get(k, "")).strip() for k in ("description", "location", "token"))
    cat, pri, lat, lng = d.get("category"), d.get("priority"), d.get("lat"), d.get("lng")
    if d.get("confirmed") is not True: return err("Please confirm first.")
    if not (desc and loc and token) or len(desc) > 1000 or len(loc) > 200: return err("Description and location are required.")
    if cat not in list(CATS) or pri not in ("Low", "Medium", "High", "Urgent"): return err("Invalid category or priority.")
    for v, m in ((lat, 90), (lng, 180)):
        if v is not None and not (isinstance(v, (int, float)) and abs(v) <= m): return err("Invalid map position.")
    old = q("SELECT cid FROM complaints WHERE token=?", (token,))
    if old: return jsonify(one(old[0]["cid"]))
    now = datetime.now()
    dept, days, _ = CATS[cat]
    days = 1 if pri == "Urgent" else max(1, days // 2) if pri == "High" else days
    cid = f"VA-{now:%Y%m%d}-{secrets.token_hex(3).upper()}"
    stamp = now.isoformat(timespec="seconds")
    q("""INSERT INTO complaints(cid,token,description,category,department,language,location,lat,lng,priority,status,created,due,updated)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (cid, token, desc, cat, dept, "te" if d.get("language") == "te" else "en", loc, lat, lng, pri,
       STATUSES[1], stamp, f"{now + timedelta(days=days):%Y-%m-%d}", stamp))
    for s in STATUSES[:2]: q("INSERT INTO history(cid,status,remarks,at) VALUES(?,?,'',?)", (cid, s, stamp))
    return jsonify(one(cid)), 201

@app.get("/api/complaints/<cid>")
def get_complaint(cid):
    c = one(cid)
    return jsonify(c) if c else err("No complaint found with that ID.", 404)

@app.get("/api/admin/complaints")
def admin_list():
    if not admin(): return err("Wrong password.", 401)
    clauses, args = [], []
    dept = request.args.get("department", "").strip()
    status = request.args.get("status", "").strip()
    priority = request.args.get("priority", "").strip()
    if dept:
        clauses.append("department=?")
        args.append(dept)
    if status:
        clauses.append("status=?")
        args.append(status)
    if priority:
        clauses.append("priority=?")
        args.append(priority)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return jsonify(q(f"SELECT * FROM complaints{where} ORDER BY id DESC", tuple(args)))

@app.get("/api/admin/stats")
def stats():
    if not admin(): return err("Wrong password.", 401)
    return jsonify(q("""SELECT count(*) total, total(status!='Resolved') pending, total(status='Under Review') review,
      total(status='In Progress') progress, total(status='Resolved') resolved, total(priority='Urgent') urgent FROM complaints""")[0])

@app.post("/api/admin/seed-samples")
def admin_seed_samples():
    if not admin(): return err("Wrong password.", 401)
    added = seed_samples(DB)
    return jsonify(added=added, message=f"Loaded {added} new fictional sample complaint(s).")

@app.patch("/api/admin/complaints/<cid>")
def update(cid):
    if not admin(): return err("Wrong password.", 401)
    d = body()
    s, note = d.get("status"), str(d.get("remarks", ""))[:500]
    if s not in STATUSES: return err("Invalid status.")
    if not one(cid): return err("Not found.", 404)
    now = datetime.now().isoformat(timespec="seconds")
    q("UPDATE complaints SET status=?,remarks=?,updated=? WHERE cid=?", (s, note, now, cid.upper()))
    q("INSERT INTO history(cid,status,remarks,at) VALUES(?,?,?,?)", (cid.upper(), s, note, now))
    return jsonify(one(cid))

if __name__ == "__main__":
    app.run(port=5000)
