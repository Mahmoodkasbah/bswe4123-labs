"""Lab 6 - shared RabbitMQ helpers: the exchange, a queue with its dead-letter queue, and publishing.
Every service that sends or receives events imports this file, so the names are written once.
"""
import json
import os
import uuid
from datetime import datetime, timezone

import pika

RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@localhost:5672/%2F")
EXCHANGE = "university"             # topic exchange: every event is published here
DEAD_EXCHANGE = "university.dead"   # messages that failed too often are moved here


def connect() -> pika.BlockingConnection:
    params = pika.URLParameters(RABBIT_URL)
    params.socket_timeout = 2           # fail fast when the broker is down,
    params.connection_attempts = 1      # instead of making the caller wait
    return pika.BlockingConnection(params)


def declare(ch, queue: str, binding_key: str) -> None:
    """Create, if they do not exist yet, the exchanges, a durable queue bound to binding_key,
    and the queue's dead-letter queue '<queue>.dead'. Safe to call many times."""
    ch.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
    ch.exchange_declare(DEAD_EXCHANGE, exchange_type="direct", durable=True)
    ch.queue_declare(f"{queue}.dead", durable=True)
    ch.queue_bind(f"{queue}.dead", DEAD_EXCHANGE, routing_key=queue)
    ch.queue_declare(queue, durable=True, arguments={
        "x-dead-letter-exchange": DEAD_EXCHANGE,   # a rejected message goes there ...
        "x-dead-letter-routing-key": queue,        # ... and lands in '<queue>.dead'
    })
    ch.queue_bind(queue, EXCHANGE, routing_key=binding_key)


def publish(routing_key: str, event: dict, message_id: str | None = None) -> str:
    """Publish one persistent event to the exchange. Returns its message id.
    Opens a connection for each call: simple and safe from many threads, but not the fastest."""
    message_id = message_id or uuid.uuid4().hex
    body = {"message_id": message_id, "type": routing_key,
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
    with connect() as conn:
        ch = conn.channel()
        ch.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
        ch.basic_publish(exchange=EXCHANGE, routing_key=routing_key, body=json.dumps(body),
                         properties=pika.BasicProperties(delivery_mode=2, message_id=message_id,
                                                         content_type="application/json"))
    return message_id
