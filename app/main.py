
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager

import psycopg
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .db import (
    LIST_FIELDS,
    ROOT,
    connect,
    execute,
    init_db,
    is_postgres,
    today,
)
from .models import (
    CATEGORIES,
    COURSES,
    STATES,
    ApplicationUpdate,
    DocumentTick,
    Login,
    Profile,
    Registration,
)
from .rules import (
    ELIGIBLE,
    REVIEW,
    application_status,
    check_eligibility,
    deadline_info,
)


SESSION_SECONDS = 7 * 24 * 3600


# ---------- helpers ----------

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=2**14,
        r=8,
        p=1
    )
    return f"{salt.hex()}${digest.hex()}"


def password_matches(password, stored):
    salt = bytes.fromhex(stored.split("$")[0])
    return secrets.compare_digest(hash_password(password, salt), stored)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def body(request, model):
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "Send a valid JSON body")

    return model.model_validate(data)


def public_student(row):
    return {
        key: row[key]
        for key in row.keys()
        if key != "password_hash"
    }


def current_student(conn, request):
    token = (
        request.headers.get("authorization", "")
        .removeprefix("Bearer ")
        .strip()
    )

    row = execute(
        conn,
        "SELECT s.* FROM sessions x JOIN students s "
        "ON s.id = x.student_id "
        "WHERE x.token_hash = ? AND x.expires_at > ?",
        (token_hash(token), int(time.time())),
    ).fetchone()

    if not row:
        raise HTTPException(401, "Please sign in")

    return dict(row)


def start_session(conn, student_id):
    token = secrets.token_urlsafe(32)

    execute(
        conn,
        "INSERT INTO sessions VALUES (?, ?, ?)",
        (
            token_hash(token),
            student_id,
            int(time.time()) + SESSION_SECONDS,
        ),
    )

    return token


def scholarship_views(conn, student, only_id=None):
    """Each scholarship with this student's eligibility, checklist and status."""

    query = "SELECT * FROM scholarships"
    args = ()

    if only_id is not None:
        query += " WHERE id = ?"
        args = (only_id,)

    documents = {}

    for doc in execute(
        conn,
        "SELECT d.id, d.scholarship_id, d.name, "
        "p.student_id IS NOT NULL AS completed "
        "FROM scholarship_documents d "
        "LEFT JOIN document_progress p "
        "ON p.document_id = d.id AND p.student_id = ? "
        "ORDER BY d.id",
        (student["id"],),
    ):
        documents.setdefault(
            doc["scholarship_id"], []
        ).append({
            "id": doc["id"],
            "name": doc["name"],
            "completed": bool(doc["completed"]),
        })

    applications = {
        a["scholarship_id"]: a
        for a in execute(
            conn,
            "SELECT * FROM applications WHERE student_id = ?",
            (student["id"],),
        )
    }

    now = today()
    views = []

    for row in execute(conn, query, args):
        item = dict(row)

        for field in LIST_FIELDS:
            item[field] = json.loads(item[field])

        docs = documents.get(item["id"], [])
        done = sum(d["completed"] for d in docs)

        application = applications.get(item["id"])
        submitted_on = (
            application["submitted_on"]
            if application else None
        )

        item.update(
            is_demo=bool(item["is_demo"]),
            documents=docs,
            documents_done=done,
            completion=round(100 * done / len(docs)) if docs else 0,
            eligibility=check_eligibility(student, item),
            application_info=deadline_info(
                item.pop("application_deadline"), now
            ),
            verification_info=deadline_info(
                item.pop("verification_deadline"), now
            ),
            status=application_status(
                application is not None,
                submitted_on,
                done,
                len(docs),
            ),
            submitted_on=submitted_on,
            college_verified=bool(
                application and application["college_verified"]
            ),
        )

        views.append(item)

    return views


def one_view(conn, student, scholarship_id):
    views = scholarship_views(conn, student, scholarship_id)

    if not views:
        raise HTTPException(404, "Scholarship not found")

    return views[0]


def dashboard_summary(views):
    """Headline numbers plus deadlines that still need action."""

    started = [
        v for v in views
        if v["status"] != "Not Started"
    ]

    open_now = [
        v for v in views
        if v["application_info"]["days_left"] >= 0
    ]

    upcoming = []

    for v in started:
        pending = []

        if v["status"] != "Submitted":
            pending.append(("Application", v["application_info"]))

        if not v["college_verified"]:
            pending.append(
                ("College verification", v["verification_info"])
            )

        upcoming += [
            {
                "scholarship_id": v["id"],
                "name": v["name"],
                "kind": kind,
                **info,
            }
            for kind, info in pending
        ]

    upcoming.sort(
        key=lambda item: (
            item["days_left"] < 0,
            abs(item["days_left"]),
        )
    )

    statuses = [
        "In Progress",
        "Documents Pending",
        "Ready to Apply",
        "Submitted",
    ]

    return {
        "total": len(views),
        "open": len(open_now),
        "eligible": sum(
            v["eligibility"]["result"] == ELIGIBLE
            for v in open_now
        ),
        "needs_review": sum(
            v["eligibility"]["result"] == REVIEW
            for v in open_now
        ),
        "started": len(started),
        "pending_documents": sum(
            len(v["documents"]) - v["documents_done"]
            for v in started
            if v["status"] != "Submitted"
        ),
        "status_counts": {
            s: sum(v["status"] == s for v in started)
            for s in statuses
        },
        "deadlines": upcoming,
    }


# ---------- routes ----------

def options(request):
    return JSONResponse({
        "courses": COURSES,
        "categories": CATEGORIES,
        "states": STATES,
    })


async def register(request):
    data = await body(request, Registration)

    fields = data.model_dump(exclude={"password"})
    fields["password_hash"] = hash_password(data.password)

    with connect() as conn:
        try:
            if is_postgres():
                columns = ", ".join(fields)
                placeholders = ", ".join(
                    f"%({field})s" for field in fields
                )

                cur = execute(
                    conn,
                    f"INSERT INTO students ({columns}) "
                    f"VALUES ({placeholders}) RETURNING id",
                    fields,
                )

                student_id = cur.fetchone()["id"]

            else:
                cur = execute(
                    conn,
                    f"INSERT INTO students ({', '.join(fields)}) "
                    f"VALUES ({', '.join(':' + f for f in fields)})",
                    fields,
                )

                student_id = cur.lastrowid

        except (sqlite3.IntegrityError, psycopg.IntegrityError):
            raise HTTPException(
                409,
                "An account with this email already exists",
            )

        return JSONResponse(
            {"token": start_session(conn, student_id)},
            201,
        )


async def login(request):
    data = await body(request, Login)

    with connect() as conn:
        row = execute(
            conn,
            "SELECT id, password_hash FROM students "
            "WHERE LOWER(email) = LOWER(?)",
            (data.email.strip(),),
        ).fetchone()

        if not row or not password_matches(
            data.password,
            row["password_hash"],
        ):
            raise HTTPException(
                401,
                "Email or password is incorrect",
            )

        return JSONResponse({
            "token": start_session(conn, row["id"])
        })


def logout(request):
    token = (
        request.headers.get("authorization", "")
        .removeprefix("Bearer ")
        .strip()
    )

    with connect() as conn:
        execute(
            conn,
            "DELETE FROM sessions WHERE token_hash = ?",
            (token_hash(token),),
        )

    return JSONResponse({"ok": True})


async def profile(request):
    if request.method == "PUT":
        data = await body(request, Profile)

    with connect() as conn:
        student = current_student(conn, request)

        if request.method == "PUT":
            fields = data.model_dump()

            try:
                execute(
                    conn,
                    f"UPDATE students SET "
                    f"{', '.join(f'{f} = :{f}' for f in fields)} "
                    "WHERE id = :id",
                    {**fields, "id": student["id"]},
                )

            except (
                sqlite3.IntegrityError,
                psycopg.IntegrityError,
            ):
                raise HTTPException(
                    409,
                    "Another account already uses this email",
                )

            student = current_student(conn, request)

        return JSONResponse(public_student(student))


def scholarships(request):
    with connect() as conn:
        student = current_student(conn, request)

        return JSONResponse(
            scholarship_views(conn, student)
        )


def dashboard(request):
    with connect() as conn:
        student = current_student(conn, request)
        views = scholarship_views(conn, student)

    return JSONResponse(dashboard_summary(views))


async def tick_document(request):
    data = await body(request, DocumentTick)
    doc_id = request.path_params["id"]

    with connect() as conn:
        student = current_student(conn, request)

        doc = execute(
            conn,
            "SELECT scholarship_id FROM scholarship_documents "
            "WHERE id = ?",
            (doc_id,),
        ).fetchone()

        if not doc:
            raise HTTPException(404, "Document not found")

        if data.completed:
            execute(
                conn,
                "INSERT OR IGNORE INTO document_progress "
                "VALUES (?, ?)",
                (student["id"], doc_id),
            )

        else:
            if (
                one_view(
                    conn, student, doc["scholarship_id"]
                )["status"] == "Submitted"
            ):
                raise HTTPException(
                    409,
                    "Undo 'Submitted' before unticking a document",
                )

            execute(
                conn,
                "DELETE FROM document_progress "
                "WHERE student_id = ? AND document_id = ?",
                (student["id"], doc_id),
            )

        return JSONResponse(
            one_view(conn, student, doc["scholarship_id"])
        )


async def application(request):
    data = (
        await body(request, ApplicationUpdate)
        if request.method == "PATCH"
        else None
    )

    sid = request.path_params["id"]

    with connect() as conn:
        student = current_student(conn, request)
        view = one_view(conn, student, sid)

        key = (student["id"], sid)
        where = "WHERE student_id = ? AND scholarship_id = ?"

        if request.method == "POST":
            if view["application_info"]["days_left"] < 0:
                raise HTTPException(
                    409,
                    "The application deadline has passed",
                )

            execute(
                conn,
                "INSERT OR IGNORE INTO applications "
                "(student_id, scholarship_id) VALUES (?, ?)",
                key,
            )

        elif view["status"] == "Not Started":
            raise HTTPException(
                404,
                "You have not started this application",
            )

        elif request.method == "DELETE":
            execute(
                conn,
                f"DELETE FROM applications {where}",
                key,
            )

        else:
            if data.submitted is True:
                if view["documents_done"] < len(view["documents"]):
                    raise HTTPException(
                        409,
                        "Complete every document before marking this as submitted",
                    )

                execute(
                    conn,
                    f"UPDATE applications "
                    f"SET submitted_on = COALESCE(submitted_on, ?) "
                    f"{where}",
                    (today().isoformat(), *key),
                )

            elif data.submitted is False:
                execute(
                    conn,
                    f"UPDATE applications "
                    f"SET submitted_on = NULL, college_verified = 0 "
                    f"{where}",
                    key,
                )

            if data.college_verified is not None:
                if (
                    data.college_verified
                    and one_view(conn, student, sid)["status"] != "Submitted"
                ):
                    raise HTTPException(
                        409,
                        "Mark the application as submitted first",
                    )

                execute(
                    conn,
                    f"UPDATE applications SET college_verified = ? "
                    f"{where}",
                    (int(data.college_verified), *key),
                )

        return JSONResponse(
            one_view(conn, student, sid)
        )


def index(request):
    return FileResponse(ROOT / "static" / "index.html")


def on_http_error(request, exc):
    return JSONResponse(
        {"error": exc.detail},
        exc.status_code,
    )


def on_invalid(request, exc):
    fields = {}

    for error in exc.errors():
        name = (
            str(error["loc"][0])
            if error["loc"]
            else "marks"
        )
        fields[name] = error["msg"].removeprefix("Value error, ")

    return JSONResponse(
        {
            "error": "Please correct the highlighted fields",
            "fields": fields,
        },
        422,
    )


# ---------- application ----------

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = Starlette(
    lifespan=lifespan,
    exception_handlers={
        HTTPException: on_http_error,
        ValidationError: on_invalid,
    },
    routes=[
        Route("/", index),
        Route("/api/options", options),
        Route("/api/register", register, methods=["POST"]),
        Route("/api/login", login, methods=["POST"]),
        Route("/api/logout", logout, methods=["POST"]),
        Route("/api/profile", profile, methods=["GET", "PUT"]),
        Route("/api/scholarships", scholarships),
        Route("/api/dashboard", dashboard),
        Route(
            "/api/documents/{id:int}",
            tick_document,
            methods=["PUT"],
        ),
        Route(
            "/api/applications/{id:int}",
            application,
            methods=["POST", "PATCH", "DELETE"],
        ),
        Mount(
            "/static",
            StaticFiles(directory=ROOT / "static"),
        ),
    ],
)


# ---------- security headers ----------

class SecurityHeadersMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))

                headers.extend([
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (
                        b"referrer-policy",
                        b"strict-origin-when-cross-origin",
                    ),
                    (
                        b"content-security-policy",
                        b"default-src 'self'; "
                        b"script-src 'self'; "
                        b"style-src 'self' 'unsafe-inline'; "
                        b"img-src 'self' data: https:; "
                        b"font-src 'self' data:; "
                        b"connect-src 'self'; "
                        b"object-src 'none'; "
                        b"base-uri 'self'; "
                        b"frame-ancestors 'none'; "
                        b"form-action 'self'",
                    ),
                ])

                message["headers"] = headers

            await send(message)

        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityHeadersMiddleware)
