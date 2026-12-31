"""Lab 8 - Enrollment Service: shared state in Redis, distributed locks, and atomic operations."""
from concurrent.futures import ThreadPoolExecutor
import contextvars
import hashlib
import os
import socket
import time

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
import redis

from messaging import publish
from observability import request_id, setup
from redis_lock import LockNotAcquired, RedisLock

COURSES_URL = os.getenv("COURSES_URL", "http://courses:8001")
TIMEOUT = float(os.getenv("COURSES_TIMEOUT", "2.0"))
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
USE_LOCK = os.getenv("USE_LOCK", "0") == "1"
LOCK_TTL_MS = int(os.getenv("LOCK_TTL_MS", "5000"))
WORK_DELAY = float(os.getenv("WORK_DELAY", "0.2"))
SEAT_MODE = os.getenv("SEAT_MODE", "normal")  # "normal" or "atomic"

# كود Lua الذري لتنفيذ الفحص والحجز في خطوة ذرية واحدة داخل Redis بدون قفل
LUA_ATOMIC_TAKE_SEAT = """
local student_id = ARGV[1]
local code = ARGV[2]
local capacity = tonumber(ARGV[3])

if redis.call('sismember', 'student:' .. student_id .. ':courses', code) == 1 then
    return -1
end

local taken = redis.call('scard', 'course:' .. code .. ':students')
if taken >= capacity then
    return -2
end

redis.call('sadd', 'course:' .. code .. ':students', student_id)
redis.call('sadd', 'student:' .. student_id .. ':courses', code)
return 1
"""

app = FastAPI(title="Enrollment Service")


@app.middleware("http")
async def add_served_by(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Served-By"] = socket.gethostname()
    return response


log = setup(app, "enrollment")
courses_api = httpx.Client(base_url=COURSES_URL, timeout=TIMEOUT)
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
saved_replies: dict[str, dict] = {}


class EnrollmentRequest(BaseModel):
    student_id: str = Field(pattern=r"^\d{9}$", examples=["120201234"])
    course_code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])


def fetch_course(code: str) -> dict:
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


def take_seat(student_id: str, code: str, capacity: int) -> None:
    """Check that a seat is free, then save the enrollment. NOT safe if two requests run it at once."""
    if r.sismember(f"student:{student_id}:courses", code):
        raise HTTPException(409, "The student is already enrolled")
    taken = r.scard(f"course:{code}:students")          # 1. check
    time.sleep(WORK_DELAY)                              # (prerequisites, fees, ... take time)
    if taken >= capacity:
        raise HTTPException(409, "The course is full")
    r.sadd(f"course:{code}:students", student_id)       # 2. save
    r.sadd(f"student:{student_id}:courses", code)


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        courses_api.get("/health/live", timeout=1.0).raise_for_status()
        r.ping()
    except Exception:
        raise HTTPException(503, "Dependencies are not reachable")
    return {"status": "ready", "container": socket.gethostname()}


@app.get("/config")
def config():
    return {
        "courses_url": COURSES_URL,
        "redis_url": REDIS_URL,
        "use_lock": USE_LOCK,
        "lock_ttl_ms": LOCK_TTL_MS,
        "work_delay": WORK_DELAY,
        "seat_mode": SEAT_MODE,
    }


@app.get("/courses/{code}/students")
def course_students(code: str):
    course = fetch_course(code)
    students = sorted(r.smembers(f"course:{code}:students"))
    enrolled = len(students)
    capacity = course["capacity"]
    return {
        "course": code,
        "capacity": capacity,
        "enrolled": enrolled,
        "overbooked_by": max(0, enrolled - capacity),
        "students": students,
    }


@app.post("/enrollments", status_code=201)
def enroll(
    request: EnrollmentRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, min_length=8, max_length=64),
):
    fingerprint = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
    if idempotency_key and idempotency_key in saved_replies:
        saved = saved_replies[idempotency_key]
        if saved["fingerprint"] != fingerprint:
            raise HTTPException(422, "This Idempotency-Key was already used for a different request")
        response.headers["Idempotent-Replayed"] = "true"
        return saved["body"]

    course = fetch_course(request.course_code)

    # حجز المقعد: إما بالطريقة الذرية أو بالقفل أو بالطريقة العادية
    if SEAT_MODE == "atomic":
        res = r.eval(LUA_ATOMIC_TAKE_SEAT, 0, request.student_id, request.course_code, course["capacity"])
        if res == -1:
            raise HTTPException(409, "The student is already enrolled")
        if res == -2:
            raise HTTPException(409, "The course is full")
    elif USE_LOCK:
        lock = RedisLock(r, f"seat:{request.course_code}", ttl_ms=LOCK_TTL_MS)
        try:
            with lock:
                take_seat(request.student_id, request.course_code, course["capacity"])
        except LockNotAcquired:
            raise HTTPException(503, "The course is busy, try again")
        finally:
            if lock.released_in_time is False:
                log.warning(
                    "lock expired before release",
                    extra={"fields": {"key": lock.key, "ttl_ms": LOCK_TTL_MS}},
                )
    else:
        take_seat(request.student_id, request.course_code, course["capacity"])

    body = {"student_id": request.student_id, "course": course}
    if idempotency_key:
        saved_replies[idempotency_key] = {"fingerprint": fingerprint, "body": body}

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

    return body


@app.get("/students/{student_id}/schedule")
def schedule(student_id: str):
    codes = sorted(r.smembers(f"student:{student_id}:courses"))
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fetch_course, code) for code in codes]
        courses = [f.result() for f in futures]
    return {"student_id": student_id, "courses": courses}