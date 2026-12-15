"""Lab Assignment 5 - exams: CLI client for the Exams Office."""
import argparse
from datetime import datetime
import hashlib
import json
import os
import sys
import threading
import time
import uuid

import httpx

SCHEDULER_URL = os.getenv("EXAMS_SCHEDULER_URL", "http://127.0.0.1:8002")
BOOKING_URL = os.getenv("EXAMS_BOOKING_URL", "http://127.0.0.1:8001")
TIMEOUT = float(os.getenv("EXAMS_TIMEOUT", "2.0"))
RETRIES = int(os.getenv("EXAMS_RETRIES", "3"))
LOG_FILE = os.getenv("EXAMS_LOG_FILE", "client.log")
log_lock = threading.Lock()


def log(level: str, message: str, rid: str, **fields):
    entry = {
        "time": datetime.now().isoformat(timespec="milliseconds"),
        "level": level,
        "service": "client",
        "request_id": rid,
        "message": message,
        **fields,
    }
    with log_lock:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def call(
    method: str,
    url: str,
    body: dict | None = None,
    key: str | None = None,
    force_retry: bool = False,
) -> tuple[httpx.Response | None, str]:
    rid = uuid.uuid4().hex[:12]
    headers = {"X-Request-ID": rid}
    if key:
        headers["Idempotency-Key"] = key
    safe = method in ("GET", "PUT", "DELETE") or key is not None or force_retry
    attempts = RETRIES if safe else 1
    path = url.split("//", 1)[1].split("/", 1)[1]
    start = time.perf_counter()

    for attempt in range(1, attempts + 1):
        try:
            reply = httpx.request(method, url, json=body, headers=headers, timeout=TIMEOUT)
            if reply.status_code < 500:
                log(
                    "INFO",
                    "request",
                    rid,
                    method=method,
                    path="/" + path,
                    status=reply.status_code,
                    attempts=attempt,
                    replayed=reply.headers.get("Idempotent-Replayed") == "true",
                    duration_ms=round((time.perf_counter() - start) * 1000, 1),
                )
                return reply, rid
            reason = f"status {reply.status_code}"
        except httpx.TimeoutException:
            reason = "timeout"
        except httpx.ConnectError:
            reason = "cannot connect"

        log("WARNING", "attempt failed", rid, attempt=attempt, reason=reason)
        if attempt < attempts:
            time.sleep(0.5 * (2 ** (attempt - 1)))

    log(
        "ERROR",
        "operation failed",
        rid,
        method=method,
        path="/" + path,
        attempts=attempts,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return None, rid


def show(reply: httpx.Response | None, rid: str, ok_text: str) -> bool:
    if reply is None:
        print(f"? no answer: the outcome is UNKNOWN. Check before trying again.  [request {rid}]")
        return False
    if reply.status_code < 300:
        again = "  (answer replayed: it was already done)" if reply.headers.get("Idempotent-Replayed") else ""
        print(f"OK {reply.status_code} {ok_text}{again}  [request {rid}]")
        return True
    error = reply.json().get("error", {})
    print(f"X {reply.status_code} {error.get('message', reply.text)}  [request {rid}]")
    for d in error.get("details", []):
        print(f"    {d['field']}: {d['problem']}")
    return False


def cmd_rooms(args):
    reply, rid = call("GET", f"{BOOKING_URL}/rooms")
    if show(reply, rid, "rooms:"):
        for r in reply.json():
            print(f"  {r['id']:<8} building {r['building']:<15} capacity {r['capacity']}")


def cmd_schedule(args):
    key = args.key or hashlib.sha256(f"exam:{args.id}".encode()).hexdigest()[:32]
    body = {
        "id": args.id,
        "course_code": args.course,
        "day": args.day,
        "start_hour": args.start,
        "end_hour": args.end,
        "students": args.students,
    }
    reply, rid = call("POST", f"{SCHEDULER_URL}/exams", body, key=key)
    if reply and reply.status_code < 300:
        rm = reply.json().get("booked_room", {}).get("id", "unknown")
        return show(reply, rid, f"exam {args.id} scheduled in room {rm}")
    return show(reply, rid, f"exam {args.id} scheduled")


def cmd_show(args):
    reply, rid = call("GET", f"{SCHEDULER_URL}/exams/{args.id}")
    if show(reply, rid, f"booking for exam {args.id}:"):
        b = reply.json()
        print(f"  room: {b['room_id']}  day: {b['day']}  time: {b['start_hour']}:00-{b['end_hour']}:00  purpose: {b['purpose']}")


def cmd_schedule_batch(args):
    with open(args.file, encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]

    results = {"ok": 0, "replayed": 0, "rejected": 0, "unknown": 0}
    start = time.perf_counter()

    for n, line in enumerate(lines, 1):
        parts = [p.strip() for p in line.split(",")]
        eid, course, day, sh, eh, st = parts[0], parts[1], parts[2], int(parts[3]), int(parts[4]), int(parts[5])
        key = hashlib.sha256(f"exam:{eid}".encode()).hexdigest()[:32]
        payload = {"id": eid, "course_code": course, "day": day, "start_hour": sh, "end_hour": eh, "students": st}
        reply, rid = call("POST", f"{SCHEDULER_URL}/exams", payload, key=key)

        if reply is None:
            results["unknown"] += 1
            status_text = "UNKNOWN"
        elif reply.headers.get("Idempotent-Replayed"):
            results["replayed"] += 1
            status_text = f"{reply.status_code} (replayed)"
        elif reply.status_code < 300:
            results["ok"] += 1
            status_text = f"{reply.status_code}"
        else:
            results["rejected"] += 1
            status_text = f"{reply.status_code}"

        print(f"[{n:>2}/{len(lines)}] {eid} ({course}) -> {status_text} [rid {rid}]", flush=True)

    print(f"\n{results} in {time.perf_counter() - start:.1f} s")


parser = argparse.ArgumentParser(prog="exams", description="Client for the Exams Office")
sub = parser.add_subparsers(required=True)

p = sub.add_parser("rooms", help="list available rooms")
p.set_defaults(func=cmd_rooms)

p = sub.add_parser("schedule", help="schedule one exam")
p.add_argument("id"); p.add_argument("course"); p.add_argument("day"); p.add_argument("start", type=int); p.add_argument("end", type=int); p.add_argument("students", type=int)
p.add_argument("--key", help="explicit idempotency key")
p.set_defaults(func=cmd_schedule)

p = sub.add_parser("show", help="show booking of one exam")
p.add_argument("id")
p.set_defaults(func=cmd_show)

p = sub.add_parser("schedule-batch", help="schedule a CSV file of exams")
p.add_argument("file")
p.set_defaults(func=cmd_schedule_batch)

if __name__ == "__main__":
    args = parser.parse_args()
    ok = args.func(args)
    sys.exit(0 if ok in (None, True) else 1)