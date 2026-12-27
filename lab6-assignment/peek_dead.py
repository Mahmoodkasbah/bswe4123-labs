# shows the messages in a dead-letter queue without removing them
#   python peek_dead.py exam_notifications.dead
#   python peek_dead.py timetable.dead

import sys

from messaging import connect

queue = sys.argv[1] if len(sys.argv) > 1 else "exam_notifications.dead"

with connect() as conn:
    ch = conn.channel()
    tags = []
    while True:
        method, props, body = ch.basic_get(queue, auto_ack=False)
        if method is None:
            break
        tags.append(method.delivery_tag)
        headers = props.headers or {}
        reason = headers.get("x-death", [{}])[0].get("reason", "?")
        print(f"{len(tags):>3}. reason={reason}  attempts={headers.get('x-attempt', 1)}  {body[:80]!r}")
    for tag in tags:
        ch.basic_nack(tag, requeue=True)     # give them back, we only look
    print(f"{len(tags)} message(s) in {queue}")
