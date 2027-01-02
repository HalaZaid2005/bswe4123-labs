"""Lab 9 - benchmark student schedule response times with and without cache.

Usage:  python bench.py 20
"""
import os
import statistics
import sys
import time
import httpx

COURSES_URL = os.getenv("UNI_COURSES_URL", "http://127.0.0.1:8001")
ENROLL_URL = os.getenv("UNI_ENROLL_URL", "http://127.0.0.1:8002")
STUDENT = "120400001"
CODES = ["BNCH0001", "BNCH0002", "BNCH0003"]
repeats = int(sys.argv[1]) if len(sys.argv) > 1 else 20

with httpx.Client(timeout=30) as http:
    http.delete(f"{ENROLL_URL}/cache/stats")
    for code in CODES:
        http.put(
            f"{COURSES_URL}/courses/{code}",
            json={"code": code, "title": f"Bench course {code[-1]}", "credits": 3, "capacity": 100},
        )
        http.post(f"{ENROLL_URL}/enrollments", json={"student_id": STUDENT, "course_code": code})

    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        http.get(f"{ENROLL_URL}/students/{STUDENT}/schedule").raise_for_status()
        times.append((time.perf_counter() - t0) * 1000)

    print(
        f"{repeats} schedules: first {times[0]:.0f} ms, median {statistics.median(times):.0f} ms, "
        f"slowest {max(times):.0f} ms"
    )
    print("cache:", http.get(f"{ENROLL_URL}/cache/stats").json())
    