"""Lab 6 - Notification worker: sends a (simulated) email for every enrollment event.
Run several copies to share the work:  WORKER=A python notifier.py

Settings (environment variables):
  NOTIFY_DELAY      seconds to "send" one email (default 0.2)
  NOTIFY_FAIL_RATE  share of emails that fail for a moment, from 0 to 1 (default 0)
  MAX_ATTEMPTS      attempts before a message goes to the dead-letter queue (default 3)
  CRASH_AFTER_SEND  crash right after sending email number N, before the ack (Phase 2)

Lab 7: the worker is named after its container, and waits for RabbitMQ instead of crashing.

Challenge: the worker is idempotent. The message_id of every sent email is kept in sent_ids.txt,
so a message that comes again (for example after a crash before the ack) is acked without sending.
"""
import json
import os
import random
import socket
import time
from datetime import datetime

import pika

from messaging import connect, declare

QUEUE, BINDING = "notifications", "enrollment.*"
WORKER = os.getenv("WORKER", socket.gethostname())    # Lab 7: in a container, the container's id
DELAY = float(os.getenv("NOTIFY_DELAY", "0.2"))
FAIL_RATE = float(os.getenv("NOTIFY_FAIL_RATE", "0"))
MAX_ATTEMPTS = int(os.getenv("MAX_ATTEMPTS", "3"))
CRASH_AFTER = int(os.getenv("CRASH_AFTER_SEND", "0"))
OUTBOX = "outbox.log"                      # every "sent" email is written here, by every worker
SENT_IDS = "sent_ids.txt"                  # challenge: ids of the messages already handled
sent_count = 0
sent_ids = set()


class TemporaryError(Exception):
    """The mail server did not answer this time; trying again later may work."""


def say(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} [{WORKER}] {text}", flush=True)


def already_sent(message_id: str) -> bool:
    """True if this message was handled before, by this worker or by another one."""
    if message_id in sent_ids:
        return True
    if os.path.exists(SENT_IDS):           # another worker may have sent it: read the file again
        with open(SENT_IDS, encoding="utf-8") as f:
            sent_ids.update(line.strip() for line in f)
    return message_id in sent_ids


def remember(message_id: str) -> None:
    sent_ids.add(message_id)
    with open(SENT_IDS, "a", encoding="utf-8") as f:
        f.write(message_id + "\n")


def send_email(event: dict) -> None:
    global sent_count
    time.sleep(DELAY)
    if random.random() < FAIL_RATE:
        raise TemporaryError("mail server not answering")
    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%H:%M:%S} {WORKER} {event['message_id']} "
                f"to {event['student_id']}: enrolled in {event['course_code']}\n")
    remember(event["message_id"])          # saved right after sending, before the ack
    sent_count += 1
    if sent_count == CRASH_AFTER:
        say("CRASH after sending, before the ack")
        os._exit(1)


def handle(ch, method, props, body):
    attempt = int((props.headers or {}).get("x-attempt", 1))
    try:
        event = json.loads(body)
        event["student_id"], event["course_code"], event["message_id"]   # required fields
    except (ValueError, KeyError, TypeError):
        say(f"POISON message, moved to {QUEUE}.dead: {body[:60]!r}")
        ch.basic_nack(method.delivery_tag, requeue=False)     # straight to the dead-letter queue
        return

    if already_sent(event["message_id"]):
        say(f"{event['message_id'][:8]} was already sent, ack without sending again")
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
        retry = pika.BasicProperties(delivery_mode=2, message_id=props.message_id,
                                     content_type=props.content_type, headers={"x-attempt": attempt + 1})
        ch.basic_publish(exchange="", routing_key=QUEUE, body=body, properties=retry)  # back to our queue only
        ch.basic_ack(method.delivery_tag)
        return

    say(f"sent {event['message_id'][:8]} to {event['student_id']} ({event['course_code']})")
    ch.basic_ack(method.delivery_tag)                          # only after the work is done


def connect_and_wait():
    """Lab 7 challenge: if RabbitMQ is not reachable yet, try again after 1, 2, 4, 8 ... seconds (at most 30)."""
    wait = 1
    while True:
        try:
            conn = connect()
            say("connected to RabbitMQ")
            return conn
        except (pika.exceptions.AMQPError, OSError) as error:
            say(f"RabbitMQ not reachable ({type(error).__name__}), trying again in {wait} s")
            time.sleep(wait)
            wait = min(wait * 2, 30)


if __name__ == "__main__":
    conn = connect_and_wait()
    ch = conn.channel()
    declare(ch, QUEUE, BINDING)
    ch.basic_qos(prefetch_count=1)                             # one unacked message at a time
    ch.basic_consume(QUEUE, handle)
    say(f"waiting for messages on '{QUEUE}' (Ctrl+C to stop)")
    try:
        ch.start_consuming()
    except KeyboardInterrupt:
        say("stopped")
