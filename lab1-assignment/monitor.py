"""Lab Assignment 1 - Health Monitor with consecutive-failure threshold."""
import time
from datetime import datetime

import httpx

SERVICES = [
    ("8001", "http://127.0.0.1:8001/health"),
    ("8002", "http://127.0.0.1:8002/health"),
    ("8003", "http://127.0.0.1:8003/health"),
]

TIMEOUT_SEC = 1.5     # مهلة الانتظار بالثواني
SLOW_MS = 500.0       # حد البطء بالمللي ثانية
INTERVAL_SEC = 2.0    # الفحص كل ثانيتين
FAIL_THRESHOLD = 3    # عدد مرات الفشل المتتالية قبل إعلان DOWN


def check_service(client: httpx.Client, url: str) -> tuple[bool, str]:
    start = time.perf_counter()
    try:
        response = client.get(url)
        response.raise_for_status()
        elapsed_ms = (time.perf_counter() - start) * 1000
        if elapsed_ms > SLOW_MS:
            return True, f"SLOW ({elapsed_ms:.0f} ms)"
        return True, f"UP ({elapsed_ms:.0f} ms)"
    except (httpx.RequestError, httpx.HTTPStatusError):
        return False, "FAILED"


def main():
    round_num = 1
    # عدّاد لحفظ مرات الفشل المتتالية لكل خدمة (يبدأ من 0)
    fail_counts = {port_name: 0 for port_name, _ in SERVICES}

    try:
        while True:
            now = datetime.now().strftime("%H:%M:%S")
            results = []
            with httpx.Client(timeout=TIMEOUT_SEC) as client:
                for port_name, url in SERVICES:
                    ok, status_text = check_service(client, url)
                    if ok:
                        fail_counts[port_name] = 0
                        results.append(f"{port_name}: {status_text}")
                    else:
                        fail_counts[port_name] += 1
                        if fail_counts[port_name] >= FAIL_THRESHOLD:
                            results.append(f"{port_name}: DOWN")
                        else:
                            results.append(
                                f"{port_name}: MISSED ({fail_counts[port_name]}/{FAIL_THRESHOLD})"
                            )

            print(f"[{now}] Round {round_num:02d} | " + " | ".join(results))
            round_num += 1
            time.sleep(INTERVAL_SEC)
    except KeyboardInterrupt:
        print("\nMonitor stopped.")


if __name__ == "__main__":
    main()