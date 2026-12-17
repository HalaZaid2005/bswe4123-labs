"""Lab Assignment 7 - Exam Scheduler Service with Health Endpoints."""
from datetime import date
import hashlib
import os
import socket
import threading
import time

import httpx
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from messaging import publish
from observability import request_id, setup

BOOKING_URL = os.getenv("BOOKING_URL", "http://bookings:8001")
TIMEOUT = float(os.getenv("BOOKING_TIMEOUT", "2.0"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

app = FastAPI(title="Exam Scheduler Service")
saved_replies: dict[str, dict] = {}
keys_lock = threading.Lock()
log = setup(app, "scheduler")
booking_api = httpx.Client(base_url=BOOKING_URL, timeout=TIMEOUT)


class ExamRequest(BaseModel):
    id: str = Field(pattern=r"^EX\d{3,4}$", examples=["EX101"])
    course_code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])
    day: date = Field(examples=["2026-12-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    students: int = Field(ge=1, le=500, examples=[35])

    @field_validator("day")
    @classmethod
    def day_not_in_past(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("day must not be in the past")
        return value

    @field_validator("end_hour")
    @classmethod
    def end_after_start(cls, value: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and value <= start:
            raise ValueError("end_hour must be greater than start_hour")
        return value


def call_booking_service(method: str, path: str, json_body: dict | None = None) -> httpx.Response:
    rid = request_id()
    last_failure_type = "connect"

    for attempt in range(MAX_RETRIES + 1):
        start = time.perf_counter()
        try:
            reply = booking_api.request(method, path, json=json_body, headers={"X-Request-ID": rid})
            if reply.status_code in (404, 409) or 400 <= reply.status_code < 500:
                return reply
            if reply.status_code >= 500:
                last_failure_type = "5xx"
            else:
                return reply
        except httpx.TimeoutException:
            last_failure_type = "timeout"
        except httpx.ConnectError:
            last_failure_type = "connect"

        if attempt < MAX_RETRIES:
            time.sleep(0.5 * (2 ** attempt))

    if last_failure_type == "timeout":
        raise HTTPException(504, "Room Booking Service did not answer in time")
    if last_failure_type == "5xx":
        raise HTTPException(502, "Room Booking Service returned an error")
    raise HTTPException(503, "Room Booking Service is unavailable")


# --- Health Endpoints ---

@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Ready only if Room Booking Service is reachable."""
    try:
        booking_api.get("/health/live", timeout=1.0).raise_for_status()
    except Exception:
        raise HTTPException(503, "Room Booking Service is not reachable")
    return {"status": "ready", "container": socket.gethostname()}


# --- Exam Scheduling Endpoints ---

@app.post("/exams", status_code=201)
def schedule_exam(
    exam: ExamRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, min_length=8, max_length=64),
):
    fingerprint = hashlib.sha256(exam.model_dump_json().encode()).hexdigest()

    if idempotency_key:
        with keys_lock:
            if idempotency_key in saved_replies:
                saved = saved_replies[idempotency_key]
                if saved["fingerprint"] != fingerprint:
                    raise HTTPException(422, "This Idempotency-Key was already used for a different request")
                response.headers["Idempotent-Replayed"] = "true"
                return saved["body"]

    booking_id = f"exam-{exam.id}"
    rooms = call_booking_service("GET", "/rooms").json()
    existing_bookings = call_booking_service("GET", "/bookings").json()

    already_booked = next((b for b in existing_bookings if b["id"] == booking_id), None)
    if already_booked:
        chosen_room = next((r for r in rooms if r["id"] == already_booked["room_id"]), {"id": already_booked["room_id"]})
    else:
        busy_room_ids = {
            b["room_id"]
            for b in existing_bookings
            if b["day"] == exam.day.isoformat()
            and exam.start_hour < b["end_hour"]
            and b["start_hour"] < exam.end_hour
        }
        candidates = [r for r in rooms if r["capacity"] >= exam.students and r["id"] not in busy_room_ids]
        if not candidates:
            raise HTTPException(409, "No free room is large enough for this exam")
        candidates.sort(key=lambda r: r["capacity"])
        chosen_room = candidates[0]

    payload = {
        "room_id": chosen_room["id"],
        "day": exam.day.isoformat(),
        "start_hour": exam.start_hour,
        "end_hour": exam.end_hour,
        "purpose": f"Exam {exam.course_code} ({exam.id})",
    }
    book_reply = call_booking_service("PUT", f"/bookings/{booking_id}", json_body=payload)
    if book_reply.status_code >= 400:
        raise HTTPException(book_reply.status_code, book_reply.text)

    body = {
        "exam_id": exam.id,
        "course_code": exam.course_code,
        "day": exam.day.isoformat(),
        "start_hour": exam.start_hour,
        "end_hour": exam.end_hour,
        "students": exam.students,
        "booked_room": chosen_room,
        "booking": book_reply.json(),
    }

    if idempotency_key:
        with keys_lock:
            saved_replies[idempotency_key] = {"fingerprint": fingerprint, "body": body}

    try:
        mid = publish(
            "exam.scheduled",
            {
                "exam_id": exam.id,
                "course_code": exam.course_code,
                "day": exam.day.isoformat(),
                "start_hour": exam.start_hour,
                "end_hour": exam.end_hour,
                "room_id": chosen_room["id"],
                "request_id": request_id(),
            },
        )
        log.info("exam event published", extra={"fields": {"message_id": mid, "exam_id": exam.id}})
    except Exception as e:
        log.error("exam event NOT published", extra={"fields": {"error": type(e).__name__}})

    return body


@app.get("/exams/{exam_id}")
def show_exam_booking(exam_id: str):
    booking_id = f"exam-{exam_id}"
    book_reply = call_booking_service("GET", f"/bookings/{booking_id}")
    if book_reply.status_code == 404:
        raise HTTPException(404, f"No booking found for exam {exam_id}")
    return book_reply.json()