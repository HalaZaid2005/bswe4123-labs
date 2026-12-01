"""Lab Assignment 4 - Observable Exam Scheduler Service."""
from datetime import date
import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import request_id, setup

BOOKING_URL = os.getenv("BOOKING_URL", "http://127.0.0.1:8001")
TIMEOUT = float(os.getenv("BOOKING_TIMEOUT", "2.0"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

app = FastAPI(title="Exam Scheduler Service")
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
    """Call Room Booking Service with X-Request-ID and exponential backoff on transient failures."""
    rid = request_id()
    last_failure_type = "connect"
    last_reason = "unknown"

    for attempt in range(MAX_RETRIES + 1):
        start = time.perf_counter()
        try:
            reply = booking_api.request(
                method,
                path,
                json=json_body,
                headers={"X-Request-ID": rid},
            )
            duration_ms = round((time.perf_counter() - start) * 1000, 1)

            if reply.status_code in (404, 409) or 400 <= reply.status_code < 500:
                log.info(
                    "called booking service",
                    extra={"fields": {"method": method, "path": path, "status": reply.status_code, "duration_ms": duration_ms}},
                )
                return reply

            if reply.status_code >= 500:
                last_failure_type = "5xx"
                last_reason = f"HTTP {reply.status_code}"
            else:
                log.info(
                    "called booking service",
                    extra={
                        "fields": {
                            "method": method,
                            "path": path,
                            "status": reply.status_code,
                            "attempt": attempt + 1,
                            "duration_ms": duration_ms,
                        }
                    },
                )
                return reply
        except httpx.TimeoutException:
            last_failure_type = "timeout"
            last_reason = f"timeout after {TIMEOUT}s"
        except httpx.ConnectError:
            last_failure_type = "connect"
            last_reason = "connection error"

        if attempt < MAX_RETRIES:
            wait_s = 0.5 * (2 ** attempt)
            log.warning(
                "retrying booking service",
                extra={
                    "fields": {
                        "method": method,
                        "path": path,
                        "attempt": attempt + 1,
                        "wait_s": wait_s,
                        "reason": last_reason,
                    }
                },
            )
            time.sleep(wait_s)
        else:
            log.error(
                "booking service failed after retries",
                extra={
                    "fields": {
                        "method": method,
                        "path": path,
                        "attempts": MAX_RETRIES + 1,
                        "reason": last_reason,
                    }
                },
            )

    if last_failure_type == "timeout":
        raise HTTPException(504, "Room Booking Service did not answer in time")
    if last_failure_type == "5xx":
        raise HTTPException(502, "Room Booking Service returned an error")
    raise HTTPException(503, "Room Booking Service is unavailable")


@app.get("/config")
def config():
    return {
        "booking_url": BOOKING_URL,
        "timeout_seconds": TIMEOUT,
        "max_retries": MAX_RETRIES,
    }


@app.post("/exams", status_code=201)
def schedule_exam(exam: ExamRequest):
    booking_id = f"exam-{exam.id}"

    rooms_reply = call_booking_service("GET", "/rooms")
    if rooms_reply.status_code >= 400:
        raise HTTPException(rooms_reply.status_code, "Error fetching rooms")
    rooms = rooms_reply.json()

    bookings_reply = call_booking_service("GET", "/bookings")
    if bookings_reply.status_code >= 400:
        raise HTTPException(bookings_reply.status_code, "Error fetching bookings")
    existing_bookings = bookings_reply.json()

    already_booked = next((b for b in existing_bookings if b["id"] == booking_id), None)
    if already_booked:
        chosen_room = next(
            (r for r in rooms if r["id"] == already_booked["room_id"]),
            {"id": already_booked["room_id"]},
        )
    else:
        busy_room_ids = {
            b["room_id"]
            for b in existing_bookings
            if b["day"] == exam.day.isoformat()
            and exam.start_hour < b["end_hour"]
            and b["start_hour"] < exam.end_hour
        }
        candidates = [
            r for r in rooms
            if r["capacity"] >= exam.students and r["id"] not in busy_room_ids
        ]
        if not candidates:
            log.info("no free room", extra={"fields": {"exam_id": exam.id, "students": exam.students}})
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
        msg = book_reply.json().get("error", {}).get("message", "Booking error")
        raise HTTPException(book_reply.status_code, msg)

    log.info(
        "exam scheduled",
        extra={"fields": {"exam_id": exam.id, "room_id": chosen_room["id"], "students": exam.students}},
    )
    return {
        "exam_id": exam.id,
        "course_code": exam.course_code,
        "students": exam.students,
        "booked_room": chosen_room,
        "booking": book_reply.json(),
    }