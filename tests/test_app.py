import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pytest
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.main import app  # noqa: E402
from app.rules import application_status, check_eligibility, deadline_info, rupees  # noqa: E402

STUDENT = dict(full_name="Asha Rao", email="asha@example.com", password="secret-pass", college="Demo College",
               course="B.Tech/B.E.", year=2, marks_type="percentage", marks=82, income=240000,
               category="OBC", state="Karnataka")
RULES = dict(min_percentage=70, max_income=300000, courses=[], years=[], categories=[], states=[], manual_checks=[])


def profile(**changes):
    return {**STUDENT, "percentage_equivalent": None, **changes}


def test_eligibility_outcomes():
    assert check_eligibility(profile(), RULES)["result"] == "Eligible"
    assert check_eligibility(profile(marks=70, income=300000), RULES)["result"] == "Eligible"
    assert check_eligibility(profile(marks=69.9), RULES)["result"] == "Not Eligible"
    assert check_eligibility(profile(income=300001), RULES)["result"] == "Not Eligible"
    assert check_eligibility(profile(), {**RULES, "manual_checks": ["Attendance"]})["result"] == "Needs Review"


def test_uncertain_is_never_eligible():
    cgpa = profile(marks_type="cgpa", marks=9.8)
    assert check_eligibility(cgpa, RULES)["result"] == "Needs Review"
    assert check_eligibility({**cgpa, "percentage_equivalent": 88}, RULES)["result"] == "Eligible"
    hidden = profile(category="Prefer not to say")
    assert check_eligibility(hidden, {**RULES, "categories": ["OBC"]})["result"] == "Needs Review"


def test_deadlines_status_and_money():
    today = date(2026, 1, 10)
    expected = {"2026-01-09": "Expired", "2026-01-10": "Due today", "2026-01-17": "Urgent",
                "2026-01-31": "Approaching", "2026-02-01": "Open"}
    assert {d: deadline_info(d, today)["status"] for d in expected} == expected
    assert application_status(False, None, 2, 4) == "Not Started"
    assert application_status(True, None, 0, 4) == "In Progress"
    assert application_status(True, None, 2, 4) == "Documents Pending"
    assert application_status(True, None, 4, 4) == "Ready to Apply"
    assert rupees(2500000) == "₹25,00,000" and rupees(500) == "₹500"



@pytest.fixture(scope="module")
def server(tmp_path_factory):
    os.environ["SCHOLARTRACK_DB"] = str(tmp_path_factory.mktemp("db") / "test.db")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    srv = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()

    while not srv.started:
        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}/api"

    srv.should_exit = True
    thread.join()

    # Remove only the accounts created by these tests.
    from app.db import connect, execute

    test_emails = (
        "asha@example.com",
        "ravi@example.com",
        "student_a_test@example.com",
        "student_b_test@example.com",
        "owner_test@example.com",
        "other_test@example.com",
    )

    with connect() as conn:
        execute(
            conn,
            "DELETE FROM students WHERE LOWER(email) IN "
            "(?, ?, ?, ?, ?, ?)",
            test_emails,
        )


def call(base, path, method="GET", data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, method=method, headers=headers,
                                     data=None if data is None else json.dumps(data).encode())
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test_full_journey(server):
    assert call(server, "/scholarships")[0] == 401
    status, bad = call(server, "/register", "POST", {**STUDENT, "email": "nope", "year": 9})
    assert status == 422 and {"email", "year"} <= bad["fields"].keys()
    assert call(server, "/register", "POST", {**STUDENT, "marks_type": "cgpa"})[0] == 422
    status, reply = call(server, "/register", "POST", STUDENT)
    assert status == 201
    token = reply["token"]
    assert call(server, "/register", "POST", STUDENT)[0] == 409
    assert call(server, "/login", "POST", {"email": STUDENT["email"], "password": "wrong"})[0] == 401
    assert call(server, "/login", "POST", {"email": "ASHA@example.com", "password": STUDENT["password"]})[0] == 200
    assert "password_hash" not in call(server, "/profile", token=token)[1]

    items = call(server, "/scholarships", token=token)[1]
    assert len(items) >= 10
    official = [i for i in items if not i["is_demo"]]
    assert {i["slug"] for i in official} == {"aicte-pragati-degree", "aicte-swanath-degree", "pm-usp-csss"}
    for i in official:
        assert i["source_url"].startswith("https://scholarships.gov.in/") and i["last_verified"]
        assert i["url"].startswith("https://scholarships.gov.in/")
        assert i["application_info"]["date"] == "2026-12-31" and i["verification_info"]["date"] == "2027-01-15"
    assert all(i["name"].startswith("[Demo]") and not i["source_url"] for i in items if i["is_demo"])
    target = next(i for i in items if i["slug"] == "first-step")
    closed = next(i for i in items if i["slug"] == "autumn-merit")
    assert target["eligibility"]["result"] == "Eligible"
    path = f"/applications/{target['id']}"
    assert call(server, f"/applications/{closed['id']}", "POST", token=token)[0] == 409
    assert call(server, path, "PATCH", {"submitted": True}, token)[0] == 404
    assert call(server, path, "POST", token=token)[1]["status"] == "In Progress"
    assert call(server, path, "PATCH", {"submitted": True}, token)[0] == 409

    first, *others = target["documents"]
    view = call(server, f"/documents/{first['id']}", "PUT", {"completed": True}, token)[1]
    assert view["status"] == "Documents Pending" and view["completion"] == 20
    for doc in others:
        view = call(server, f"/documents/{doc['id']}", "PUT", {"completed": True}, token)[1]
    assert view["status"] == "Ready to Apply" and view["completion"] == 100
    assert call(server, path, "PATCH", {"college_verified": True}, token)[0] == 409
    assert call(server, path, "PATCH", {"submitted": True}, token)[1]["status"] == "Submitted"
    assert call(server, f"/documents/{first['id']}", "PUT", {"completed": False}, token)[0] == 409
    assert call(server, path, "PATCH", {"college_verified": True}, token)[1]["college_verified"]

    summary = call(server, "/dashboard", token=token)[1]
    assert summary["started"] == 1 and summary["pending_documents"] == 0 and summary["deadlines"] == []

    other = call(server, "/register", "POST", {**STUDENT, "email": "ravi@example.com"})[1]["token"]
    assert call(server, "/dashboard", token=other)[1]["started"] == 0  # data is private per student
    assert call(server, "/logout", "POST", token=token)[0] == 200
    assert call(server, "/profile", token=token)[0] == 401


def official(slug):
    records = json.loads((Path(__file__).resolve().parent.parent / "data" / "scholarships.json").read_text())
    return next(r for r in records if r["slug"] == slug)


def test_official_schemes_are_never_auto_confirmed():
    for slug in ("aicte-pragati-degree", "aicte-swanath-degree", "pm-usp-csss"):
        result = check_eligibility(profile(year=1), official(slug))
        assert result["result"] == "Needs Review", slug


def test_official_limits():
    csss, pragati, swanath = official("pm-usp-csss"), official("aicte-pragati-degree"), official("aicte-swanath-degree")
    assert check_eligibility(profile(year=1, income=450000), csss)["result"] == "Needs Review"
    assert check_eligibility(profile(year=1, income=450001), csss)["result"] == "Not Eligible"
    assert check_eligibility(profile(year=2), csss)["result"] == "Not Eligible"
    assert check_eligibility(profile(year=1, course="Diploma"), csss)["result"] == "Not Eligible"
    assert check_eligibility(profile(year=1, income=800001), pragati)["result"] == "Not Eligible"
    assert check_eligibility(profile(year=3), pragati)["result"] == "Not Eligible"
    assert any("Year of study" in r for r in check_eligibility(profile(year=2), pragati)["review"])
    assert any("Course" in r for r in check_eligibility(profile(course="BCA"), swanath)["review"])
    assert check_eligibility(profile(course="B.Com"), swanath)["result"] == "Not Eligible"

def test_demo_deadline_update_preserves_student_progress(tmp_path, monkeypatch):
    from app import db as db_module

    project = Path(__file__).resolve().parent.parent
    test_root = tmp_path / "project"
    (test_root / "app").mkdir(parents=True)
    (test_root / "data").mkdir()

    (test_root / "app" / "schema.sql").write_text(
        (project / "app" / "schema.sql").read_text(encoding="utf-8"),
        encoding="utf-8"
    )

    data_path = test_root / "data" / "scholarships.json"
    records = json.loads(
        (project / "data" / "scholarships.json").read_text(encoding="utf-8")
    )
    data_path.write_text(json.dumps(records), encoding="utf-8")

    monkeypatch.setattr(db_module, "ROOT", test_root)
    monkeypatch.setenv("SCHOLARTRACK_DB", str(tmp_path / "deadline-test.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db_module.init_db()

    with db_module.connect() as conn:
        student_id = conn.execute(
            """INSERT INTO students
            (full_name, email, password_hash, college, course, year,
             marks_type, marks, income, category, state)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("Test Student", "test@example.com", "test-hash", "Demo College",
             "B.Tech/B.E.", 1, "percentage", 80, 200000, "General", "Telangana")
        ).lastrowid

        scholarship = conn.execute(
            "SELECT id FROM scholarships WHERE slug = 'attendance-care'"
        ).fetchone()
        scholarship_id = scholarship["id"]

        document = conn.execute(
            "SELECT id FROM scholarship_documents WHERE scholarship_id = ? LIMIT 1",
            (scholarship_id,)
        ).fetchone()
        document_id = document["id"]

        conn.execute(
            "INSERT INTO applications (student_id, scholarship_id) VALUES (?, ?)",
            (student_id, scholarship_id)
        )
        conn.execute(
            "INSERT INTO document_progress (student_id, document_id) VALUES (?, ?)",
            (student_id, document_id)
        )

    for record in records:
        if record["slug"] == "attendance-care":
            record["application_in_days"] = 15

    data_path.write_text(json.dumps(records), encoding="utf-8")

    db_module.init_db()

    with db_module.connect() as conn:
        updated = conn.execute(
            "SELECT application_deadline FROM scholarships WHERE id = ?",
            (scholarship_id,)
        ).fetchone()

        application = conn.execute(
            "SELECT id FROM applications WHERE student_id = ? AND scholarship_id = ?",
            (student_id, scholarship_id)
        ).fetchone()

        progress = conn.execute(
            "SELECT document_id FROM document_progress WHERE student_id = ?",
            (student_id,)
        ).fetchone()

        assert updated["application_deadline"] == (
            db_module.today() + __import__("datetime").timedelta(days=15)
        ).isoformat()
        assert application is not None
        assert progress["document_id"] == document_id

def test_two_students_have_separate_document_progress(server):
    student_a = call(
        server, "/register", "POST",
        {**STUDENT, "email": "student_a_test@example.com"}
    )[1]["token"]

    student_b = call(
        server, "/register", "POST",
        {**STUDENT, "email": "student_b_test@example.com"}
    )[1]["token"]

    scholarships_a = call(server, "/scholarships", token=student_a)[1]
    target = next(s for s in scholarships_a if s["slug"] == "attendance-care")

    scholarship_id = target["id"]
    document_id = target["documents"][0]["id"]

    assert call(
        server, f"/applications/{scholarship_id}", "POST", token=student_a
    )[0] == 200

    assert call(
        server, f"/applications/{scholarship_id}", "POST", token=student_b
    )[0] == 200

    call(
        server, f"/documents/{document_id}", "PUT",
        {"completed": True}, student_a
    )

    view_a = next(
        s for s in call(server, "/scholarships", token=student_a)[1]
        if s["id"] == scholarship_id
    )

    view_b = next(
        s for s in call(server, "/scholarships", token=student_b)[1]
        if s["id"] == scholarship_id
    )

    assert view_a["documents_done"] == 1
    assert view_b["documents_done"] == 0
    assert view_a["completion"] == 25
    assert view_b["completion"] == 0
def test_student_cannot_modify_another_students_application(server):
    student_a = call(
        server, "/register", "POST",
        {**STUDENT, "email": "owner_test@example.com"}
    )[1]["token"]

    student_b = call(
        server, "/register", "POST",
        {**STUDENT, "email": "other_test@example.com"}
    )[1]["token"]

    scholarships = call(server, "/scholarships", token=student_a)[1]
    target = next(s for s in scholarships if s["slug"] == "attendance-care")
    scholarship_id = target["id"]

    # Student A creates the application.
    assert call(
        server, f"/applications/{scholarship_id}", "POST",
        token=student_a
    )[0] == 200

    # Student B cannot update or delete Student A's application.
    assert call(
        server, f"/applications/{scholarship_id}", "PATCH",
        {"submitted": True}, student_b
    )[0] == 404

    assert call(
        server, f"/applications/{scholarship_id}", "DELETE",
        token=student_b
    )[0] == 404

    # Student A's application must still exist and remain unchanged.
    owner_view = next(
        s for s in call(server, "/scholarships", token=student_a)[1]
        if s["id"] == scholarship_id
    )

    other_view = next(
        s for s in call(server, "/scholarships", token=student_b)[1]
        if s["id"] == scholarship_id
    )

    assert owner_view["status"] == "In Progress"
    assert other_view["status"] == "Not Started"
