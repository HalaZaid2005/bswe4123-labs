"""Lab 9 - Enrollment Service with Redis Cache-Aside layer."""
from concurrent.futures import ThreadPoolExecutor
import contextvars
import json
import os
import socket
import time

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
import redis

from messaging import publish
from observability import request_id, setup

COURSES_URL = os.getenv("COURSES_URL", "http://courses:8001")
TIMEOUT = float(os.getenv("COURSES_TIMEOUT", "2.0"))
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CACHE_TTL = int(os.getenv("CACHE_TTL", "30"))

app = FastAPI(title="Enrollment Service")
log = setup(app, "enrollment")
courses_api = httpx.Client(base_url=COURSES_URL, timeout=TIMEOUT)
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)


class EnrollmentRequest(BaseModel):
    student_id: str = Field(pattern=r"^\d{9}$", examples=["120201234"])
    course_code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])


def fetch_course_from_service(code: str) -> dict:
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


def fetch_course(code: str) -> dict:
    """Cache-aside: check cache first; on miss, ask Courses Service and cache answer."""
    if CACHE_TTL > 0:
        cached = r.get(f"cache:course:{code}")
        if cached:
            r.incr("cache:hits")
            return json.loads(cached)
        r.incr("cache:misses")

    course = fetch_course_from_service(code)

    if CACHE_TTL > 0:
        r.set(f"cache:course:{code}", json.dumps(course), ex=CACHE_TTL)
    return course


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        courses_api.get("/health/live", timeout=1.0).raise_for_status()
        r.ping()
    except Exception:
        raise HTTPException(503, "Dependencies not ready")
    return {"status": "ready", "container": socket.gethostname()}


@app.get("/config")
def config():
    return {"courses_url": COURSES_URL, "cache_ttl": CACHE_TTL}


@app.get("/cache/stats")
def cache_stats():
    hits = int(r.get("cache:hits") or 0)
    misses = int(r.get("cache:misses") or 0)
    total = hits + misses
    hit_rate = (hits / total) if total > 0 else 0.0
    return {"hits": hits, "misses": misses, "total": total, "hit_rate": round(hit_rate, 3)}


@app.delete("/cache/stats")
def reset_cache_stats():
    r.delete("cache:hits", "cache:misses")
    return Response(status_code=204)


@app.post("/enrollments", status_code=201)
def enroll(request: EnrollmentRequest):
    course = fetch_course(request.course_code)
    r.sadd(f"student:{request.student_id}:courses", request.course_code)
    try:
        publish("enrollment.created", {"student_id": request.student_id, "course_code": request.course_code})
    except Exception:
        pass
    return {"student_id": request.student_id, "course": course}


@app.get("/students/{student_id}/schedule")
def schedule(student_id: str):
    codes = sorted(r.smembers(f"student:{student_id}:courses"))
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fetch_course, code) for code in codes]
        courses = [f.result() for f in futures]
    return {"student_id": student_id, "courses": courses}