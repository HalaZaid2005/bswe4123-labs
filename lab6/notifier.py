"""Lab 6 - Idempotent Notification worker with sent_ids tracking."""
from datetime import datetime
import json
import os
import random
import time
import pika
from messaging import connect, declare

QUEUE, BINDING = "notifications", "enrollment.*"
WORKER = os.getenv("WORKER", f"worker-{os.getpid()}")
DELAY = float(os.getenv("NOTIFY_DELAY", "0.2"))
FAIL_RATE = float(os.getenv("NOTIFY_FAIL_RATE", "0"))
MAX_ATTEMPTS = int(os.getenv("MAX_ATTEMPTS", "3"))
CRASH_AFTER = int(os.getenv("CRASH_AFTER_SEND", "0"))
OUTBOX = "outbox.log"
SENT_IDS_FILE = "sent_ids.txt"
sent_count = 0


def load_sent_ids() -> set[str]:
    if not os.path.exists(SENT_IDS_FILE):
        return set()
    with open(SENT_IDS_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())


def record_sent_id(mid: str) -> None:
    with open(SENT_IDS_FILE, "a", encoding="utf-8") as f:
        f.write(mid + "\n")


class TemporaryError(Exception):
    pass


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [{WORKER}] {text}", flush=True)


def send_email(event: dict) -> None:
    global sent_count
    time.sleep(DELAY)
    if random.random() < FAIL_RATE:
        raise TemporaryError("mail server not answering")
    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(
            f"{datetime.now():%H:%M:%S} {WORKER} {event['message_id']} "
            f"to {event['student_id']}: enrolled in {event['course_code']}\n"
        )
    record_sent_id(event["message_id"])
    sent_count += 1
    if sent_count == CRASH_AFTER:
        say("CRASH after sending, before the ack")
        os._exit(1)


def handle(ch, method, props, body):
    attempt = int((props.headers or {}).get("x-attempt", 1))
    try:
        event = json.loads(body)
        event["student_id"], event["course_code"], event["message_id"]
    except (ValueError, KeyError, TypeError):
        say(f"POISON message, moved to {QUEUE}.dead: {body[:60]!r}")
        ch.basic_nack(method.delivery_tag, requeue=False)
        return

    # فحص منع التكرار
    sent_ids = load_sent_ids()
    if event["message_id"] in sent_ids:
        say(f"SKIPPING already sent email for {event['message_id'][:8]}")
        ch.basic_ack(method.delivery_tag)
        return

    try:
        send_email(event)
    except TemporaryError as error:
        if attempt >= MAX_ATTEMPTS:
            say(f"{event['message_id'][:8]} failed {attempt} times, moved to {QUEUE}.dead")
            ch.basic_nack(method.delivery_tag, requeue=False)
            return
        wait = 0.5 * 2 ** (attempt - 1)
        say(f"{event['message_id'][:8]} attempt {attempt} failed ({error}); retry in {wait} s")
        time.sleep(wait)
        retry = pika.BasicProperties(
            delivery_mode=2,
            message_id=props.message_id,
            content_type=props.content_type,
            headers={"x-attempt": attempt + 1},
        )
        ch.basic_publish(exchange="", routing_key=QUEUE, body=body, properties=retry)
        ch.basic_ack(method.delivery_tag)
        return

    say(f"sent {event['message_id'][:8]} to {event['student_id']} ({event['course_code']})")
    ch.basic_ack(method.delivery_tag)


if __name__ == "__main__":
    conn = connect()
    ch = conn.channel()
    declare(ch, QUEUE, BINDING)
    ch.basic_qos(prefetch_count=1)
    ch.basic_consume(QUEUE, handle)
    say(f"waiting for messages on '{QUEUE}' (Ctrl+C to stop)")
    try:
        ch.start_consuming()
    except KeyboardInterrupt:
        say("stopped")