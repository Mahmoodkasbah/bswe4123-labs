"""Lab 6 bonus - move the valid messages from notifications.dead back to notifications.
A message that is valid JSON with the required fields is published again to 'notifications'
(with x-attempt back to 1). A poison message is left in the dead-letter queue for a person.
Usage:  python dlq_requeue.py
"""
import json

import pika

from messaging import connect

DEAD, QUEUE = "notifications.dead", "notifications"

with connect() as conn:
    ch = conn.channel()
    moved, kept, poison = 0, [], []
    while True:
        method, props, body = ch.basic_get(DEAD, auto_ack=False)
        if method is None:
            break
        try:
            event = json.loads(body)
            event["student_id"], event["course_code"], event["message_id"]
        except (ValueError, KeyError, TypeError):
            poison.append(body)
            kept.append(method.delivery_tag)        # leave it in the dead-letter queue
            continue
        props = pika.BasicProperties(delivery_mode=2, message_id=event["message_id"],
                                     content_type="application/json", headers={"x-attempt": 1})
        ch.basic_publish(exchange="", routing_key=QUEUE, body=body, properties=props)
        ch.basic_ack(method.delivery_tag)          # remove it from the dead-letter queue
        moved += 1
        print(f"moved back   {event['message_id'][:8]} to {event['student_id']} ({event['course_code']})")
    for tag in kept:
        ch.basic_nack(tag, requeue=True)
    for body in poison:
        print(f"left in dead {body[:60]!r}")
    print(f"{moved} moved back to {QUEUE}, {len(poison)} poison message(s) left in {DEAD}")
