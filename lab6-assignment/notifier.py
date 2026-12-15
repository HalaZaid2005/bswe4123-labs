"""Lab Assignment 6 - Exam Notifier Consumer."""
from datetime import datetime
import json
import os
import random
import time
import pika
from messaging import connect, declare

QUEUE, BINDING = "exam.notifications", "exam.scheduled"
WORKER = os.getenv("WORKER", f"worker-{os.getpid()}")
FAIL_RATE = float(os.getenv("NOTIFY_FAIL_RATE", "0"))
OUTBOX = "outbox.log"
SENT_IDS_FILE = "sent_ids.txt"


def load_sent_ids() -> set[str]:
    if not os.path.exists(SENT_IDS_FILE):
        return set()
    with open(SENT_IDS_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())


def record_sent_id(mid: str) -> None:
    with open(SENT_IDS_FILE, "a", encoding="utf-8") as f:
        f.write(mid + "\n")


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [{WORKER}] {text}", flush=True)


def handle(ch, method, props, body):
    attempt = int((props.headers or {}).get("x-attempt", 1))
    try:
        event = json.loads(body)
        event["exam_id"], event["course_code"], event["message_id"]
    except (ValueError, KeyError, TypeError):
        say(f"POISON message moved to dead-letter: {body[:50]!r}")
        ch.basic_nack(method.delivery_tag, requeue=False)
        return

    # تخطي ما عولج مسبقاً لمنع تكرار الإيميل
    if event["message_id"] in load_sent_ids():
        say(f"SKIP duplicate event {event['message_id'][:8]} for {event['exam_id']}")
        ch.basic_ack(method.delivery_tag)
        return

    # محاكاة فشل مؤقت بنسبة FAIL_RATE
    if random.random() < FAIL_RATE:
        if attempt >= 3:
            say(f"{event['message_id'][:8]} failed 3 times, moved to dead-letter")
            ch.basic_nack(method.delivery_tag, requeue=False)
            return
        wait = 0.5 * (2 ** (attempt - 1))
        say(f"{event['message_id'][:8]} attempt {attempt} failed; retrying in {wait}s...")
        time.sleep(wait)
        retry_props = pika.BasicProperties(
            delivery_mode=2,
            message_id=props.message_id,
            content_type=props.content_type,
            headers={"x-attempt": attempt + 1},
        )
        ch.basic_publish(exchange="", routing_key=QUEUE, body=body, properties=retry_props)
        ch.basic_ack(method.delivery_tag)
        return

    # إرسال الإيميل (كتابة سطر في outbox.log)
    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(
            f"{datetime.now():%H:%M:%S} {WORKER} {event['message_id']} "
            f"Exam {event['exam_id']} for {event['course_code']} scheduled on {event['day']} in room {event.get('room_id')}\n"
        )
    record_sent_id(event["message_id"])
    say(f"SENT email for {event['exam_id']} ({event['course_code']})")
    ch.basic_ack(method.delivery_tag)


if __name__ == "__main__":
    conn = connect()
    ch = conn.channel()
    declare(ch, QUEUE, BINDING)
    ch.basic_qos(prefetch_count=1)
    ch.basic_consume(QUEUE, handle)
    say(f"waiting for exam events on '{QUEUE}' (Ctrl+C to stop)")
    try:
        ch.start_consuming()
    except KeyboardInterrupt:
        say("stopped")