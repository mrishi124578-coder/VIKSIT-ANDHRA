# Viksit Andhra (hackathon prototype)

## Run
    python -m venv venv
    venv\Scripts\activate          # Mac/Linux: source venv/bin/activate
    pip install -r requirements.txt
    copy .env.example .env         # Mac/Linux: cp
Edit `.env`: set ADMIN_PASSWORD and, optionally, GEMINI_API_KEY (free key from Google AI Studio). Then:

    python app.py
Open http://127.0.0.1:5000 in Chrome. Without a key, labelled rule-based classification is used.

## Pages
- `/` — Report a complaint by voice or text (Telugu/English), follow-up questions, voice corrections, map pin, read-aloud summary & confirmation
- `/track` — Track complaint ID with database history timeline and **Speak ID** voice search
- `/dashboard` — Password-protected department dashboard with department/status/priority filters, color-coded Leaflet map, status updates, and fictional sample loader
- `/about` — Problem statement, tech stack, and prototype disclaimer

## Fictional sample complaints
Load 6 clearly labeled `[FICTIONAL SAMPLE]` Andhra Pradesh demo complaints using the **Load fictional samples** button on `/dashboard`, or run:

    python sample_data.py

## Test
    python -m unittest -v test_app.py

## Team Git flow
    git clone <repo-url>
    git checkout -b your-feature
    git add . && git commit -m "message"
    git push -u origin your-feature
    git pull origin main
Never commit `.env`.

## 3-minute demo
1. (0:00) Problem and disclaimer.
2. (0:30) Say "There is a water leakage near my house", give a landmark, move the pin, say "yes".
3. (1:30) Track the ID and read it aloud.
4. (2:00) Department tab: change status to In Progress with a remark.
5. (2:30) Track again in Telugu; state limitations.
