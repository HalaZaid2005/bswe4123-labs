"""Lab Assignment 8 - Exam Scheduler Service with Redis & Distributed Concurrency Control."""
from datetime import date
import json
import os
import socket
import time

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
import redis

from observability import setup
from redis_lock import LockNotAcquired, RedisLock

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
PROTECTION_MODE = os.getenv("PROTECTION_MODE", "none")  # none, lock, atomic
LOCK_TTL_MS = int(os.getenv("LOCK_TTL_MS", "5000"))
WORK_DELAY = float(os.getenv("WORK_DELAY", "0.2"))

app = FastAPI(title="Exam Scheduler Service")


@app.middleware("http")
async def add_served_by(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Served-By"] = socket.gethostname()
    return response


log = setup(app, "scheduler")
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)


class BookingRequest(BaseModel):
    id: str = Field(pattern=r"^EX\d{3,4}$", examples=["EX101"])
    room_id: str = Field(examples=["B205"])
    day: date = Field(examples=["2026-12-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    course_code: str = Field(default="BSWE4321")


# تهيئة القاعات في Redis عند بدء التشغيل
if not r.exists("rooms:initialized"):
    r.hset("room:B205", mapping={"id": "B205", "building": "Engineering", "capacity": 40})
    r.hset("room:A101", mapping={"id": "A101", "building": "Science", "capacity": 20})
    r.hset("room:C301", mapping={"id": "C301", "building": "IT", "capacity": 80})
    r.set("rooms:initialized", "1")


def book_room_unprotected(req: BookingRequest) -> dict:
    # فحص وحفظ منفصلين (Race Condition)
    slot_key = f"booked:{req.room_id}:{req.day}:{req.start_hour}"
    if r.exists(slot_key):
        raise HTTPException(409, f"Room {req.room_id} is already booked at {req.start_hour}:00")

    time.sleep(WORK_DELAY)  # محاكاة التحقق من التجهيزات والتضارب

    booking_data = req.model_dump_json()
    r.set(slot_key, req.id)
    r.rpush(f"history:{req.room_id}:{req.day}:{req.start_hour}", req.id)
    return req.model_dump()


def book_room_with_lock(req: BookingRequest) -> dict:
    lock_name = f"room:{req.room_id}:{req.day}:{req.start_hour}"
    lock = RedisLock(r, lock_name, ttl_ms=LOCK_TTL_MS)
    try:
        with lock:
            slot_key = f"booked:{req.room_id}:{req.day}:{req.start_hour}"
            if r.exists(slot_key):
                raise HTTPException(409, f"Room {req.room_id} is already booked at {req.start_hour}:00")
            time.sleep(WORK_DELAY)
            r.set(slot_key, req.id)
            r.rpush(f"history:{req.room_id}:{req.day}:{req.start_hour}", req.id)
            return req.model_dump()
    except LockNotAcquired:
        raise HTTPException(503, "Room lock is busy, try again")


def book_room_atomic(req: BookingRequest) -> dict:
    # خطوة ذرية واحدة عبر SET ... NX
    slot_key = f"booked:{req.room_id}:{req.day}:{req.start_hour}"
    if not r.set(slot_key, req.id, nx=True):
        raise HTTPException(409, f"Room {req.room_id} is already booked at {req.start_hour}:00")
    r.rpush(f"history:{req.room_id}:{req.day}:{req.start_hour}", req.id)
    return req.model_dump()


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        r.ping()
    except Exception:
        raise HTTPException(503, "Redis not reachable")
    return {"status": "ready", "container": socket.gethostname()}


@app.get("/config")
def config():
    return {
        "protection_mode": PROTECTION_MODE,
        "lock_ttl_ms": LOCK_TTL_MS,
        "work_delay": WORK_DELAY,
    }


@app.post("/bookings", status_code=201)
def make_booking(req: BookingRequest):
    if PROTECTION_MODE == "lock":
        return book_room_with_lock(req)
    elif PROTECTION_MODE == "atomic":
        return book_room_atomic(req)
    else:
        return book_room_unprotected(req)


@app.get("/bookings/{room_id}/{day}/{start_hour}/count")
def get_slot_count(room_id: str, day: str, start_hour: int):
    history = r.lrange(f"history:{room_id}:{day}:{start_hour}", 0, -1)
    return {
        "room_id": room_id,
        "day": day,
        "start_hour": start_hour,
        "successful_bookings": len(history),
        "booked_exams": history,
        "double_booked": len(history) > 1,
    }