import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

DB_PATH = os.environ.get("DB_PATH", "events.db")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = FastAPI(title="Event Registration API")


# ---------- Database ----------
def get_conn() -> sqlite3.Connection:
    # isolation_level=None -> transaksiyanı özümüz idarə edirik (BEGIN IMMEDIATE)
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db():
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                name     TEXT    NOT NULL,
                date     TEXT    NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0)
            );
            CREATE TABLE IF NOT EXISTS registrations (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL REFERENCES events(id),
                name     TEXT    NOT NULL,
                email    TEXT    NOT NULL,
                UNIQUE (event_id, email)
            );
            """
        )


init_db()


# ---------- Schemas ----------
class EventIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    date: datetime
    capacity: int = Field(gt=0)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name boş ola bilməz")
        return v


class RegistrationIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(max_length=254)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name boş ola bilməz")
        return v

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("email formatı yanlışdır")
        return v


# ---------- Error handlers (qısa JSON xəta) ----------
@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    parts = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"] if x != "body")
        parts.append(f"{loc}: {e['msg']}")
    return JSONResponse(status_code=422, content={"error": "; ".join(parts)})


# ---------- Endpoints ----------
@app.post("/events", status_code=201)
def create_event(payload: EventIn):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO events (name, date, capacity) VALUES (?, ?, ?)",
            (payload.name, payload.date.isoformat(), payload.capacity),
        )
        return {
            "id": cur.lastrowid,
            "name": payload.name,
            "date": payload.date.isoformat(),
            "capacity": payload.capacity,
        }


@app.post("/events/{event_id}/registrations", status_code=201)
def register(event_id: int, payload: RegistrationIn):
    with db() as conn:
        # BEGIN IMMEDIATE: yazma kilidini dərhal alır. Eyni anda gələn digər
        # sorğular bu transaksiya bitənə qədər növbədə gözləyir. Beləliklə
        # "say -> yoxla -> əlavə et" ardıcıllığı bölünməz (atomik) olur.
        conn.execute("BEGIN IMMEDIATE")
        try:
            event = conn.execute(
                "SELECT id, capacity FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if event is None:
                conn.execute("ROLLBACK")
                raise HTTPException(404, "Tədbir tapılmadı")

            count = conn.execute(
                "SELECT COUNT(*) AS c FROM registrations WHERE event_id = ?",
                (event_id,),
            ).fetchone()["c"]
            if count >= event["capacity"]:
                conn.execute("ROLLBACK")
                raise HTTPException(409, "Tədbirdə boş yer qalmayıb")

            try:
                cur = conn.execute(
                    "INSERT INTO registrations (event_id, name, email) VALUES (?, ?, ?)",
                    (event_id, payload.name, payload.email),
                )
            except sqlite3.IntegrityError:
                # UNIQUE (event_id, email) pozuldu
                conn.execute("ROLLBACK")
                raise HTTPException(409, "Bu e-poçt ilə artıq qeydiyyatdan keçilib")

            conn.execute("COMMIT")
            return {
                "id": cur.lastrowid,
                "event_id": event_id,
                "name": payload.name,
                "email": payload.email,
            }
        except HTTPException:
            raise
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


@app.get("/events/{event_id}")
def get_event(event_id: int):
    with db() as conn:
        event = conn.execute(
            "SELECT id, name, date, capacity FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        if event is None:
            raise HTTPException(404, "Tədbir tapılmadı")
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM registrations WHERE event_id = ?", (event_id,)
        ).fetchone()["c"]
        return {
            "id": event["id"],
            "name": event["name"],
            "date": event["date"],
            "capacity": event["capacity"],
            "registered_count": count,
            "remaining_spots": event["capacity"] - count,
        }
