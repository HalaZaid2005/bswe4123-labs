"""Lab 6 - Stats consumer: keeps a count of enrollments per course."""
from collections import Counter
from datetime import datetime
import json
from messaging import connect, declare

QUEUE, BINDING = "stats", "enrollment.*"
counts = Counter()


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [stats] {text}", flush=True)


def handle(ch, method, props, body):
    try:
        event = json.loads(body)
        course = event["course_code"]
        counts[course] += 1
        say(f"enrollment in {course} (total for course: {counts[course]})")
    except Exception as e:
        say(f"error parsing event: {e}")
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