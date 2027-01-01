"""Lab Assignment 8 - Send 20 bookings for the same room and hour at the same moment."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import sys
import threading
import time
import httpx

URLS = ["http://127.0.0.1:8002", "http://127.0.0.1:8003", "http://127.0.0.1:8004"]
ROOM = "B205"
DAY = "2026-12-10"
HOUR = int(sys.argv[1]) if len(sys.argv) > 1 else 10
COUNT = 20

barrier = threading.Barrier(COUNT)


def send_one(i):
    url = URLS[i % len(URLS)]
    payload = {
        "id": f"EX{100 + i:03d}",
        "room_id": ROOM,
        "day": DAY,
        "start_hour": HOUR,
        "end_hour": HOUR + 2,
        "course_code": f"BSWE{4000 + i}",
    }
    barrier.wait()
    t0 = time.perf_counter()
    try:
        resp = httpx.post(f"{url}/bookings", json=payload, timeout=25)
        return resp.status_code, resp.headers.get("X-Served-By", "?"), time.perf_counter() - t0
    except Exception as e:
        return type(e).__name__, "-", time.perf_counter() - t0


t_start = time.perf_counter()
with ThreadPoolExecutor(max_workers=COUNT) as pool:
    results = list(pool.map(send_one, range(COUNT)))
total_time = time.perf_counter() - t_start

print(f"\nResults for Room {ROOM} at {HOUR}:00 on {DAY}:")
print(f"  Status codes : {dict(Counter(r[0] for r in results))}")
print(f"  Served by    : {dict(Counter(r[1] for r in results))}")
print(f"  Total time   : {total_time:.2f} s")

# التحقق من الحالة الفعلية المخزنة في Redis
state = httpx.get(f"{URLS[0]}/bookings/{ROOM}/{DAY}/{HOUR}/count", timeout=5).json()
print(f"  In Redis     : {state['successful_bookings']} booking(s) saved -> Double booked: {state['double_booked']}")
print(f"  Exams saved  : {state['booked_exams']}")