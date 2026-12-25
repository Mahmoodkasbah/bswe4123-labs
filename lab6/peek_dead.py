"""Lab 6 - show the messages waiting in a dead-letter queue, without removing them.
Usage:  python peek_dead.py                # looks at notifications.dead
"""
import sys

from messaging import connect

queue = sys.argv[1] if len(sys.argv) > 1 else "notifications.dead"

with connect() as conn:
    ch = conn.channel()
    ch.basic_qos(prefetch_count=0)
    held, n = [], 0
    while True:
        method, props, body = ch.basic_get(queue, auto_ack=False)
        if method is None:
            break
        n += 1
        reason = (props.headers or {}).get("x-death", [{}])[0].get("reason", "?")
        print(f"{n:>3}. reason={reason:<9} attempts={(props.headers or {}).get('x-attempt', 1)}  {body[:70]!r}")
        held.append(method.delivery_tag)
    for tag in held:                        # give every message back: this script only looks
        ch.basic_nack(tag, requeue=True)
    print(f"{n} message(s) in {queue}")
