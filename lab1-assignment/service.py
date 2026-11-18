"""Lab Assignment 1 - Info & Health Service."""
import os
import socket
import time
from datetime import datetime, timezone

from fastapi import FastAPI

app = FastAPI(title="Lab Assignment 1 Service")

# حفظ وقت بدء تشغيل السيرفر بالثواني
START_TIME = time.time()

# قراءة قيمة التأخير الاختيارية لمحاكاة البطء في الخطوة 3 (الافتراضي 0)
HEALTH_DELAY = float(os.getenv("HEALTH_DELAY", "0"))


@app.get("/info")
def info(delay: float = 0.0):
    if delay > 0:
        time.sleep(delay)
    return {
        "host": socket.gethostname(),
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health")
def health():
    # إذا حددنا تأخيراً لهذه النسخة، تنتظر قبل الرد
    if HEALTH_DELAY > 0:
        time.sleep(HEALTH_DELAY)

    uptime = round(time.time() - START_TIME, 2)
    return {
        "status": "ok",
        "uptime_seconds": uptime,
    }