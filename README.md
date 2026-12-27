# ScholarTrack
## Smart Scholarship Discovery & Application Readiness Platform

**Team:** QuadraTech
**College:** CMR College of Engineering & Technology (CMRCET)
**Problem Statement:** HLT-WEB-16 – Scholarship Application Readiness

**Live Application:** https://scholartrack-v380.onrender.com/

---

## 1. Overview

ScholarTrack is a scholarship discovery and application readiness platform that helps students identify scholarship opportunities, understand eligibility requirements, prepare necessary documents, and track application deadlines.

The platform provides a centralized dashboard to simplify scholarship discovery and application preparation.

ScholarTrack is a tracking and readiness platform. It does not submit applications to external scholarship portals or guarantee scholarship approval.

## 2. Key Features

- **Student Registration and Login:** Individual student accounts and authentication.
- **Scholarship Discovery:** Browse available scholarships with details about providers, award amounts and deadlines.
- **Eligibility Screening:** Evaluate scholarship requirements against student profile information.
- **Needs Review:** Highlight conditions that require additional verification.
- **Document Checklist:** Track required documents and save document preparation progress.
- **Application Tracking:** Monitor application preparation status.
- **Deadline Tracker:** Track application and college verification deadlines separately.
- **Student Profile:** Maintain personal and academic information.
- **Persistent Storage:** Store student accounts, applications and progress in the configured database.

## 3. Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, Starlette, Pydantic |
| Database | SQLite / PostgreSQL |
| PostgreSQL hosting | Neon |
| Web hosting | Render |
| Database connectivity | psycopg |
| Testing | pytest |
| Server | Uvicorn |

**Note:** The backend uses Starlette and Pydantic; it does not use FastAPI or SQLAlchemy.

## 4. Application Architecture

The application follows a frontend–backend–database architecture.

1. The frontend provides the student dashboard and interactive pages.
2. JavaScript communicates with the backend through API requests.
3. The Starlette backend handles authentication, scholarship discovery, eligibility screening, document tracking and applications.
4. The database stores student information and application progress.
5. The database configuration supports SQLite for local development and PostgreSQL for deployment.

## 5. Database

ScholarTrack supports two database configurations:

- **SQLite:** Used for local development.
- **PostgreSQL:** Used in the deployed application through Neon.

PostgreSQL schema: `app/schema_postgres.sql`

Database connection is configured using the `DATABASE_URL` environment variable.

Never commit database passwords or connection strings to the repository.

## 6. Scholarship Dataset

The application currently includes 13 scholarship records:

- 3 official scholarship scheme records.
- 10 fictional demonstration records.

Official scheme records include source references, verification dates and notes about conditions requiring confirmation.

Demo records are fictional examples intended to demonstrate application features. They must not be presented as real scholarship opportunities.

Scholarship dates and eligibility requirements can change. Students should verify current information through the relevant official portals before applying.

## 7. Local Installation and Setup

### Prerequisites

- Python 3.10 or later
- Git

### Clone the repository

```bash
git clone https://github.com/bayyaramsindhu-gif/ScholarTrack.git
cd ScholarTrack
```

### Create a virtual environment

```bash
python -m venv venv
```

### Activate the environment

Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
source venv/bin/activate
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Initialize and run the application

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:

http://127.0.0.1:8000

By default, local development uses SQLite when `DATABASE_URL` is not configured.

## 8. Running Tests

Run the test suite using:

```bash
python -m pytest -v
```

The project includes tests for application workflows and database-related behavior.

## 9. Deployment

ScholarTrack is deployed using:

- **Hosting:** Render Web Service (Free instance)
- **Database:** Neon PostgreSQL
- **Source control:** GitHub

Live application:

https://scholartrack-v380.onrender.com/

### Render configuration

Build command:

```bash
pip install -r requirements.txt
```

Start command:

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Environment variable:

```text
DATABASE_URL=<your PostgreSQL connection string>
```

The database connection string must be configured securely in the hosting provider's environment settings.

## 10. Project Structure

ScholarTrack/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── db.py
│   ├── models.py
│   ├── rules.py
│   ├── schema.sql
│   └── schema_postgres.sql
├── data/
│   └── scholarships.json
├── static/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── tests/
│   └── test_app.py
├── .gitignore
├── requirements.txt
└── README.md

## 11. Demonstration Workflow

A demonstration of ScholarTrack can cover:

1. Register a student account and log in.
2. View the dashboard and scholarship recommendations.
3. Discover scholarships and inspect eligibility requirements.
4. Open scholarship details and review official source references.
5. Track required documents using the checklist.
6. View application progress in My Applications.
7. Review application and college verification deadlines.
8. Update profile information and verify persistence after signing in again.

## 12. Current Limitations

- Some scholarship conditions require manual verification against official guidelines.
- Demo scholarship records are fictional.
- Scholarship deadline information is reference data and does not automatically update from official portals.
- ScholarTrack does not submit applications to external portals.
- Email verification, password recovery and automated deadline reminders are not currently implemented.

## 13. Team QuadraTech

**Institution:** CMR College of Engineering & Technology (CMRCET)

- Bayyaram Sindhuja
- B. Sneha
- T. Sadhvika
- S. Gayathri

---

**ScholarTrack – Making Scholarship Discovery and Application Preparation Easier.**