"""Lab 3 - Enrollment Service: calls Courses Service over HTTP.
Lab 4 - validation, logs, and error formats.
Lab 6 - publishes events to RabbitMQ.
Lab 7 - health endpoints for Docker Compose."""
from concurrent.futures import ThreadPoolExecutor
import contextvars
import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from messaging import publish
from observability import request_id, setup

COURSES_URL = os.getenv("COURSES_URL", "http://localhost:8001")
TIMEOUT = float(os.getenv("COURSES_TIMEOUT", "2.0"))

app = FastAPI(title="Enrollment Service")
log = setup(app, "enrollment")
courses_api = httpx.Client(base_url=COURSES_URL, timeout=TIMEOUT)


class EnrollmentRequest(BaseModel):
    student_id: str = Field(pattern=r"^\d{9}$", examples=["120201234"])
    course_code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])


enrollments: dict[str, set[str]] = {}


def fetch_course(code: str) -> dict:
    start = time.perf_counter()
    try:
        reply = courses_api.get(f"/courses/{code}", headers={"X-Request-ID": request_id()})
    except httpx.TimeoutException:
        raise HTTPException(504, "The Courses Service did not answer in time")
    except httpx.ConnectError:
        raise HTTPException(503, "The Courses Service is unavailable")

    if reply.status_code == 404:
        raise HTTPException(404, f"Course {code} not found")
    if reply.status_code >= 500:
        raise HTTPException(502, "The Courses Service failed to answer correctly")
    reply.raise_for_status()
    return reply.json()


# --- Health Endpoints (Lab 7) ---

@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Ready only when the Courses Service answers: without it, no enrollment can succeed."""
    try:
        courses_api.get("/health/live", timeout=1.0).raise_for_status()
    except Exception:
        raise HTTPException(503, "The Courses Service is not reachable")
    return {"status": "ready"}


@app.get("/config")
def config():
    return {"courses_url": COURSES_URL, "timeout_seconds": TIMEOUT}


@app.post("/enrollments", status_code=201)
def enroll(request: EnrollmentRequest):
    course = fetch_course(request.course_code)
    taken = sum(request.course_code in codes for codes in enrollments.values())
    if taken >= course["capacity"]:
        raise HTTPException(409, "The course is full")
    codes = enrollments.setdefault(request.student_id, set())
    if request.course_code in codes:
        raise HTTPException(409, "The student is already enrolled")
    codes.add(request.course_code)

    log.info("student enrolled", extra={"fields": {"student_id": request.student_id, "code": request.course_code}})

    try:
        mid = publish(
            "enrollment.created",
            {
                "student_id": request.student_id,
                "course_code": request.course_code,
                "request_id": request_id(),
            },
        )
        log.info("event published", extra={"fields": {"message_id": mid}})
    except Exception as error:
        log.error("event NOT published", extra={"fields": {"error": type(error).__name__}})

    return {"student_id": request.student_id, "course": course}


@app.get("/students/{student_id}/schedule")
def schedule(student_id: str):
    codes = sorted(enrollments.get(student_id, set()))
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fetch_course, code) for code in codes]
        courses = [f.result() for f in futures]
    return {"student_id": student_id, "courses": courses}