# messaging.py - shared RabbitMQ code (based on messaging.py from Lab 6)
# the exchange, the queues with their dead-letter queues, publish(), and one reliable
# consume() used by both consumers (notifier.py and timetable.py)

import json
import os
import time
import uuid
from datetime import datetime, timezone

import pika

RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@localhost:5672/%2F")
EXCHANGE = "exams"              # topic exchange for the exam events
DEAD_EXCHANGE = "exams.dead"    # failed messages go through here to '<queue>.dead'
MAX_ATTEMPTS = 3

REQUIRED = ["message_id", "exam_id", "date", "slot", "room", "students"]


class TemporaryError(Exception):
    """something failed this time, trying again later may work"""


def connect():
    params = pika.URLParameters(RABBIT_URL)
    params.socket_timeout = 2           # don't make the caller wait if the broker is down
    params.connection_attempts = 1
    return pika.BlockingConnection(params)


def declare(ch, queue, binding_key):
    # durable exchange and queue, and '<queue>.dead' for the messages that keep failing
    ch.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
    ch.exchange_declare(DEAD_EXCHANGE, exchange_type="direct", durable=True)
    ch.queue_declare(f"{queue}.dead", durable=True)
    ch.queue_bind(f"{queue}.dead", DEAD_EXCHANGE, routing_key=queue)
    ch.queue_declare(queue, durable=True, arguments={
        "x-dead-letter-exchange": DEAD_EXCHANGE,
        "x-dead-letter-routing-key": queue,
    })
    ch.queue_bind(queue, EXCHANGE, routing_key=binding_key)


def publish(routing_key, event):
    message_id = uuid.uuid4().hex
    body = {"message_id": message_id, "type": routing_key,
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
    with connect() as conn:
        ch = conn.channel()
        ch.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
        ch.basic_publish(exchange=EXCHANGE, routing_key=routing_key, body=json.dumps(body),
                         properties=pika.BasicProperties(delivery_mode=2,   # persistent
                                                         message_id=message_id,
                                                         content_type="application/json"))
    return message_id


def consume(queue, binding_key, name, work, already_done):
    """Run a reliable consumer.
    work(event)          does the job, raises TemporaryError if it should be retried
    already_done(mid)    True if this message_id was handled before"""

    def say(text):
        print(f"{datetime.now():%H:%M:%S} [{name}] {text}", flush=True)

    def handle(ch, method, props, body):
        attempt = int((props.headers or {}).get("x-attempt", 1))

        try:
            event = json.loads(body)
            for field in REQUIRED:
                event[field]
        except (ValueError, KeyError, TypeError):
            say(f"MALFORMED message, moved to {queue}.dead: {body[:50]!r}")
            ch.basic_nack(method.delivery_tag, requeue=False)     # to the dead-letter queue at once
            return

        mid = event["message_id"][:8]
        if already_done(event["message_id"]):
            say(f"{mid} {event['exam_id']} already handled, ack without doing it again")
            ch.basic_ack(method.delivery_tag)
            return

        try:
            work(event)
        except TemporaryError as error:
            if attempt >= MAX_ATTEMPTS:
                say(f"{mid} {event['exam_id']} failed {attempt} times, moved to {queue}.dead")
                ch.basic_nack(method.delivery_tag, requeue=False)
                return
            wait = 0.5 * 2 ** (attempt - 1)          # 0.5 s, then 1 s
            say(f"{mid} {event['exam_id']} attempt {attempt} failed ({error}), retry in {wait} s")
            time.sleep(wait)
            again = pika.BasicProperties(delivery_mode=2, message_id=props.message_id,
                                         content_type=props.content_type,
                                         headers={"x-attempt": attempt + 1})
            ch.basic_publish(exchange="", routing_key=queue, body=body, properties=again)
            ch.basic_ack(method.delivery_tag)
            return

        say(f"{mid} {event['exam_id']} done (attempt {attempt})")
        ch.basic_ack(method.delivery_tag)             # ack only after the work

    # Lab Assignment 7: wait for RabbitMQ with backoff (1, 2, 4 ... at most 30 s), at the start
    # and also when the connection is lost later, instead of crashing
    wait = 1
    while True:
        try:
            conn = connect()
            ch = conn.channel()
            declare(ch, queue, binding_key)
            ch.basic_qos(prefetch_count=1)
            ch.basic_consume(queue, handle)
            say(f"connected, waiting on '{queue}'")
            wait = 1
            ch.start_consuming()
        except KeyboardInterrupt:
            say("stopped")
            return
        except (pika.exceptions.AMQPError, OSError) as error:
            say(f"RabbitMQ not reachable ({type(error).__name__}), trying again in {wait} s")
            time.sleep(wait)
            wait = min(wait * 2, 30)
