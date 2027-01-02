"""Lab 9 - Courses Service: Redis Primary (writes) & Replica (reads)."""
import asyncio
import os
import socket

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
import redis

from observability import setup

app = FastAPI(title="Courses Service")

WRITE_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
READ_URL = os.getenv("READ_URL", "redis://redis-replica:6379/0")
SYNC_REPLICAS = int(os.getenv("SYNC_REPLICAS", "0"))
COURSES_DELAY = float(os.getenv("COURSES_DELAY", "0"))

primary = redis.Redis.from_url(WRITE_URL, decode_responses=True, socket_timeout=2)
replica = redis.Redis.from_url(READ_URL, decode_responses=True, socket_timeout=2)

log = setup(app, "courses")


@app.middleware("http")
async def slow_down(request: Request, call_next):
    if COURSES_DELAY > 0:
        await asyncio.sleep(COURSES_DELAY)
    return await call_next(request)


class Course(BaseModel):
    code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])
    title: str = Field(min_length=3, max_length=100, examples=["Distributed Software Systems"])
    credits: int = Field(ge=1, le=4, examples=[2])
    capacity: int = Field(ge=1, le=300, examples=[40])

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the title cannot be only spaces")
        return value.strip()


def read(code: str) -> Course | None:
    raw = replica.hget("courses", code)
    return Course.model_validate_json(raw) if raw else None


def write(course: Course, response: Response) -> None:
    primary.hset("courses", course.code, course.model_dump_json())
    if SYNC_REPLICAS > 0:
        acked = primary.wait(SYNC_REPLICAS, 500)
        response.headers["X-Replicas-Acked"] = str(acked)
        if acked < SYNC_REPLICAS:
            log.warning("write not copied in time", extra={"fields": {"code": course.code, "acked": acked}})
            raise HTTPException(503, "Saved on the primary, but not copied to the replica in time")


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        primary.ping()
        replica.ping()
    except Exception:
        raise HTTPException(503, "Redis connection failed")
    return {"status": "ready", "container": socket.gethostname()}


@app.get("/replication")
def replication_status():
    p_info = primary.info("replication")
    r_info = replica.info("replication")
    return {
        "primary": {"role": p_info.get("role"), "connected_slaves": p_info.get("connected_slaves")},
        "replica": {
            "role": r_info.get("role"),
            "master_link_status": r_info.get("master_link_status"),
            "master_sync_in_progress": r_info.get("master_sync_in_progress"),
        },
    }


@app.get("/courses")
def list_courses():
    raw_dict = replica.hgetall("courses")
    return [Course.model_validate_json(v) for v in raw_dict.values()]


@app.get("/courses/{code}")
def get_course(code: str):
    course = read(code)
    if not course:
        raise HTTPException(status_code=404, detail=f"Course {code} not found")
    return course


@app.post("/courses", status_code=201)
def create_course(course: Course, response: Response):
    if primary.hexists("courses", course.code):
        raise HTTPException(status_code=409, detail=f"Course {course.code} already exists")
    write(course, response)
    return course


@app.put("/courses/{code}")
def replace_course(code: str, course: Course, response: Response):
    if course.code != code:
        raise HTTPException(status_code=400, detail="The code in the URL and in the body differ")
    write(course, response)
    return course


@app.delete("/courses/{code}", status_code=204)
def delete_course(code: str):
    if not primary.hexists("courses", code):
        raise HTTPException(status_code=404, detail=f"Course {code} not found")
    primary.hdel("courses", code)
    return Response(status_code=204)