"""Lab Assignment 7 - Timetable Service."""
from datetime import datetime
import json
import os
import time
import pika
from messaging import connect, declare

QUEUE, BINDING = "exam.timetable", "exam.scheduled"
TIMETABLE_FILE = "timetable.json"
seen_message_ids = set()


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [timetable] {text}", flush=True)


def load_timetable() -> dict:
    if not os.path.exists(TIMETABLE_FILE):
        return {}
    with open(TIMETABLE_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except Exception:
            return {}


def save_timetable(data: dict) -> None:
    with open(TIMETABLE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def handle(ch, method, props, body):
    try:
        event = json.loads(body)
        mid = event["message_id"]
        exam_id = event["exam_id"]
        day = event["day"]
    except Exception:
        ch.basic_nack(method.delivery_tag, requeue=False)
        return

    if mid in seen_message_ids:
        ch.basic_ack(method.delivery_tag)
        return

    table = load_timetable()
    day_exams = table.setdefault(day, [])
    if not any(e["exam_id"] == exam_id for e in day_exams):
        day_exams.append({
            "exam_id": exam_id,
            "course_code": event["course_code"],
            "start_hour": event["start_hour"],
            "end_hour": event["end_hour"],
            "room_id": event["room_id"],
        })
        save_timetable(table)
        say(f"ADDED {exam_id} to timetable for {day}")
    seen_message_ids.add(mid)
    ch.basic_ack(method.delivery_tag)


if __name__ == "__main__":
    conn = None
    wait_s = 1
    while not conn:
        try:
            conn = connect()
        except Exception:
            say(f"waiting for RabbitMQ... retrying in {wait_s}s")
            time.sleep(wait_s)
            wait_s = min(wait_s * 2, 30)

    ch = conn.channel()
    declare(ch, QUEUE, BINDING)
    ch.basic_qos(prefetch_count=1)
    ch.basic_consume(QUEUE, handle)
    say(f"waiting on '{QUEUE}'")
    try:
        ch.start_consuming()
    except KeyboardInterrupt:
        say("stopped")