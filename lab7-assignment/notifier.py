"""Lab Assignment 7 - Exam Notifier Worker."""
from datetime import datetime
import json
import os
import random
import socket
import time
import pika
from messaging import connect, declare

QUEUE, BINDING = "exam.notifications", "exam.scheduled"
WORKER = os.getenv("WORKER", socket.gethostname())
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
    except Exception:
        ch.basic_nack(method.delivery_tag, requeue=False)
        return

    if event["message_id"] in load_sent_ids():
        say(f"SKIP duplicate event {event['message_id'][:8]} for {event['exam_id']}")
        ch.basic_ack(method.delivery_tag)
        return

    if random.random() < FAIL_RATE:
        if attempt >= 3:
            ch.basic_nack(method.delivery_tag, requeue=False)
            return
        wait = 0.5 * (2 ** (attempt - 1))
        time.sleep(wait)
        retry_props = pika.BasicProperties(delivery_mode=2, message_id=props.message_id, headers={"x-attempt": attempt + 1})
        ch.basic_publish(exchange="", routing_key=QUEUE, body=body, properties=retry_props)
        ch.basic_ack(method.delivery_tag)
        return

    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%H:%M:%S} {WORKER} {event['message_id']} Exam {event['exam_id']} scheduled in {event.get('room_id')}\n")
    record_sent_id(event["message_id"])
    say(f"SENT email for {event['exam_id']}")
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