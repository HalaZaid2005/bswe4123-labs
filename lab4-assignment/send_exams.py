"""Lab Assignment 4 - Send 50 exam requests and analyze bookings.log + scheduler.log."""
from datetime import date, timedelta
import json
import statistics
import sys
import httpx

SCHEDULER = "http://127.0.0.1:8002"


def send_50_exams():
    slots = [(8, 10), (10, 12), (12, 14), (14, 16)]
    sizes = [15, 30, 50]
    statuses = {}

    with httpx.Client(base_url=SCHEDULER, timeout=30.0) as client:
        for i in range(50):
            start_h, end_h = slots[i % 4]
            exam_day = date.today() + timedelta(days=1 + (i // 4))
            payload = {
                "id": f"EX{100 + i:03d}",
                "course_code": f"BSWE{4301 + (i % 10)}",
                "day": exam_day.isoformat(),
                "start_hour": start_h,
                "end_hour": end_h,
                "students": sizes[i % 3],
            }
            reply = client.post("/exams", json=payload)
            statuses[reply.status_code] = statuses.get(reply.status_code, 0) + 1
            print(f"[{i+1:02d}/50] {payload['id']} -> {reply.status_code} (rid={reply.headers.get('X-Request-ID')})")

    print("\nSummary status codes:", dict(sorted(statuses.items())))


def analyze_logs():
    entries = []
    for path in ("bookings.log", "scheduler.log"):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    entries.sort(key=lambda e: e["time"])

    exam_requests = [
        e for e in entries
        if e.get("service") == "scheduler"
        and e.get("message") == "request"
        and e.get("path") == "/exams"
    ]
    retried_ids = {
        e["request_id"]
        for e in entries
        if e.get("service") == "scheduler" and e.get("message") == "retrying booking service"
    }

    succeeded_ids = [e["request_id"] for e in exam_requests if e.get("status") == 201]
    succeeded_after_retry = [rid for rid in succeeded_ids if rid in retried_ids]

    durations = [e["duration_ms"] for e in exam_requests]
    p50 = statistics.median(durations)
    p95 = statistics.quantiles(durations, n=20)[18] if len(durations) >= 2 else durations[0]

    status_counts = {}
    for e in exam_requests:
        st = e["status"]
        status_counts[st] = status_counts.get(st, 0) + 1

    print(f"Total POST /exams requests : {len(exam_requests)}")
    print(f"Status counts              : {dict(sorted(status_counts.items()))}")
    print(f"Succeeded after retry      : {len(succeeded_after_retry)}")
    print(f"POST /exams p50            : {p50:.1f} ms")
    print(f"POST /exams p95            : {p95:.1f} ms")

    if succeeded_after_retry:
        sample_id = succeeded_after_retry[0]
        print(f"\nFull trail across both services for retried success request_id={sample_id}:")
        for e in entries:
            if e.get("request_id") == sample_id:
                extra = {
                    k: v for k, v in e.items()
                    if k not in ("time", "level", "service", "request_id", "message")
                }
                print(f"  {e['time']}  {e['service']:<10} {e['level']:<7} {e['message']:<28} {extra}")


if __name__ == "__main__":
    if "--analyze" in sys.argv:
        analyze_logs()
    else:
        send_50_exams()