"""Lab 8 - many students try to take the last seats at the same moment.

    python rush.py RUSH0001 5 30      # course RUSH0001 with 5 seats, 30 students at once
"""
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

COURSES_URL = os.getenv("UNI_COURSES_URL", "http://127.0.0.1:8001")
ENROLL_URLS = os.getenv("RUSH_URLS", "http://127.0.0.1:8002,http://127.0.0.1:8003,http://127.0.0.1:8004").split(",")

code, capacity, students = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
httpx.put(
    f"{COURSES_URL}/courses/{code}",
    timeout=5,
    json={"code": code, "title": "Rush test course", "credits": 1, "capacity": capacity},
).raise_for_status()

start_together = threading.Barrier(students)


def one_student(n: int):
    url = ENROLL_URLS[n % len(ENROLL_URLS)]
    body = {"student_id": f"{120300000 + n}", "course_code": code}
    start_together.wait()
    t0 = time.perf_counter()
    try:
        reply = httpx.post(f"{url}/enrollments", json=body, timeout=30)
        return reply.status_code, reply.headers.get("X-Served-By", "?"), time.perf_counter() - t0
    except httpx.HTTPError as error:
        return type(error).__name__, "-", time.perf_counter() - t0


t0 = time.perf_counter()
with ThreadPoolExecutor(max_workers=students) as pool:
    results = list(pool.map(one_student, range(students)))
total = time.perf_counter() - t0

print(f"answers:   {dict(Counter(status for status, _, _ in results))}")
print(f"served by: {dict(Counter(copy for _, copy, _ in results))}")
print(f"slowest:   {max(t for _, _, t in results):.2f} s   whole rush: {total:.2f} s")
state = httpx.get(f"{ENROLL_URLS[0]}/courses/{code}/students", timeout=5).json()
print(
    f"in Redis:  {state['enrolled']} students for {state['capacity']} seats"
    f"  -> overbooked by {state['overbooked_by']}"
)