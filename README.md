# ScholarTrack
Smart Scholarship Discovery & Application Readiness Platform · Team QuadraTech · HLT-WEB-16

## Run it (Python 3.10+)

### 1. Create a virtual environment
python -m venv venv

### 2. Activate it

Windows CMD:
venv\Scripts\activate.bat

Windows PowerShell:
.\venv\Scripts\Activate.ps1

Linux/macOS:
source venv/bin/activate

### 3. Install dependencies
pip install -r requirements.txt

### 4. Start the application
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000

### Run tests
python -m pytest -v

## Stack
HTML, CSS, JavaScript; Python with Starlette and Pydantic; SQLite through the built-in `sqlite3` module.
**This is not FastAPI or SQLAlchemy.** FastAPI is built on Starlette and Pydantic, so porting the routes is
straightforward; replacing the SQL with SQLAlchemy models is the larger job.

## Layout
    app/schema.sql   tables, keys, constraints
    app/rules.py     eligibility, deadline and status rules (pure functions)
    app/models.py    input validation
    app/db.py        connection and seeding
    app/main.py      REST API
    static/          single-page frontend
    data/            scholarship records
    tests/           rule tests and a full API journey

## Data
13 records: **3 official schemes** (AICTE Pragati Degree, AICTE Swanath Degree, PM-USP CSSS) and **10 fictional demo records**.
Official records carry `source_url`, `deadline_source_url`, `last_verified` and `verification_notes`
(open questions, also shown in the app). They cover fresh applications only and never return "Eligible",
because the profile cannot test conditions such as gender, board percentile or family circumstances.

As checked on 2026-12-26: applications until **31 Dec 2026**, institute verification until **15 Jan 2027**.
Always verify the latest application and institute verification deadlines on the official National Scholarship Portal before applying. Dates displayed in ScholarTrack are reference dates and may change.
These dates do not update themselves. To change them, edit `data/scholarships.json` (including
`last_verified`) and restart. Official records reload on every start; accounts and progress are kept.

Demo deadlines count from when each record is first added. Deleting `scholartrack.db` resets them
and also deletes accounts.

`"courses": ["BCA?"]` or `"years": ["2?"]` means "possible but unconfirmed" and gives Needs Review.

## Three-minute demo
1. Register with a CGPA and no percentage equivalent: marks-based awards show Needs Review.
2. Add the equivalent under My Profile: results update.
3. Open an official scheme to show its sources, then Campus Care Bursary: college verification closes *before* the application.
4. Start Tech Futures (needs a B.Tech, BCA, MCA or M.Tech profile), tick documents, watch status change.
5. Show Dashboard and Deadlines.

## Limits (say these if judges ask)
No email verification, password reset, login rate limit, admin panel or reminders. The sign-in token is kept
in browser storage. Use HTTPS and address these before any public deployment.


