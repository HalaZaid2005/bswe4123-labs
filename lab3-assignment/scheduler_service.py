"""Lab Assignment 3 - Exam Scheduler Service."""
from datetime import date
import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator

BOOKING_URL = os.getenv("BOOKING_URL", "http://127.0.0.1:8001")
TIMEOUT = float(os.getenv("BOOKING_TIMEOUT", "2.0"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

app = FastAPI(title="Exam Scheduler Service")


class ExamRequest(BaseModel):
    id: str = Field(min_length=2, examples=["EX101"])
    course_code: str = Field(min_length=3, examples=["BSWE4321"])
    day: date = Field(examples=["2026-12-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    students: int = Field(ge=1, examples=[35])

    @model_validator(mode="after")
    def validate_hours(self):
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be greater than start_hour")
        return self


def call_booking_service(method: str, path: str, json_body: dict | None = None) -> httpx.Response:
    """Call Room Booking Service with exponential backoff on timeout, connection error, or 5xx."""
    for attempt in range(MAX_RETRIES + 1):
        reason = None
        try:
            with httpx.Client(base_url=BOOKING_URL, timeout=TIMEOUT) as client:
                reply = client.request(method, path, json=json_body)

            # لا نعيد المحاولة أبداً مع أخطاء 404 أو 409 (أو أي خطأ 4xx)
            if reply.status_code in (404, 409) or 400 <= reply.status_code < 500:
                return reply
            if reply.status_code >= 500:
                reason = f"HTTP {reply.status_code}"
            else:
                if attempt > 0:
                    print(f"[ok] {method} {path} succeeded on attempt {attempt + 1} -> {reply.status_code}")
                return reply
        except httpx.TimeoutException:
            reason = f"timeout after {TIMEOUT}s"
        except httpx.ConnectError:
            reason = "connection error"

        if attempt < MAX_RETRIES:
            wait_s = 0.5 * (2 ** attempt)  # 0.5s, 1.0s, 2.0s, ...
            print(
                f"[retry] {method} {path} failed ({reason}); "
                f"waiting {wait_s:.1f}s before attempt {attempt + 2}/{MAX_RETRIES + 1}..."
            )
            time.sleep(wait_s)
        else:
            print(f"[fail] {method} {path} failed ({reason}) after {MAX_RETRIES + 1} attempts.")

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
        raise HTTPException(rooms_reply.status_code, rooms_reply.json().get("detail", "Error fetching rooms"))
    rooms = rooms_reply.json()

    bookings_reply = call_booking_service("GET", "/bookings")
    if bookings_reply.status_code >= 400:
        raise HTTPException(bookings_reply.status_code, bookings_reply.json().get("detail", "Error fetching bookings"))
    existing_bookings = bookings_reply.json()

    # إذا كان هذا الامتحان محجوزاً مسبقاً (إعادة محاولة لنفس الامتحان)، نستخدم نفس القاعة دون حجز ثانٍ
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
        candidates = [
            r for r in rooms
            if r["capacity"] >= exam.students and r["id"] not in busy_room_ids
        ]
        if not candidates:
            raise HTTPException(409, "No free room is large enough for this exam")
        # اختيار أصغر قاعة تسع عدد الطلاب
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
    if book_reply.status_code == 404:
        raise HTTPException(404, book_reply.json().get("detail", "Room not found"))
    if book_reply.status_code == 409:
        raise HTTPException(409, book_reply.json().get("detail", "Booking conflict"))
    if book_reply.status_code >= 400:
        raise HTTPException(book_reply.status_code, book_reply.text)

    return {
        "exam_id": exam.id,
        "course_code": exam.course_code,
        "students": exam.students,
        "booked_room": chosen_room,
        "booking": book_reply.json(),
    }