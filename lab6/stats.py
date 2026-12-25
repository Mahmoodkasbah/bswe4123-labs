"""Lab 6 challenge - a second subscriber: counts the enrollments of every course.
It has its OWN queue 'stats', bound to enrollment.*, so it gets a copy of every event,
while the notifiers share the events of the 'notifications' queue.
Usage:  python stats.py
"""
import json
from collections import Counter
from datetime import datetime

from messaging import connect, declare

QUEUE, BINDING = "stats", "enrollment.*"
per_course = Counter()


def handle(ch, method, props, body):
    try:
        event = json.loads(body)
        code = event["course_code"]
    except (ValueError, KeyError, TypeError):
        ch.basic_nack(method.delivery_tag, requeue=False)     # broken message -> stats.dead
        return
    per_course[code] += 1
    total = sum(per_course.values())
    counts = ", ".join(f"{c}: {n}" for c, n in sorted(per_course.items()))
    print(f"{datetime.now():%H:%M:%S} [stats] {total:>3} events | {counts}", flush=True)
    ch.basic_ack(method.delivery_tag)


if __name__ == "__main__":
    conn = connect()
    ch = conn.channel()
    declare(ch, QUEUE, BINDING)
    ch.basic_qos(prefetch_count=10)
    ch.basic_consume(QUEUE, handle)
    print(f"[stats] waiting for messages on '{QUEUE}' (Ctrl+C to stop)", flush=True)
    try:
        ch.start_consuming()
    except KeyboardInterrupt:
        print("[stats] stopped")
