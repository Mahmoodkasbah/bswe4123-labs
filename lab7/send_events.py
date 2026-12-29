"""Lab 6 - publish test events straight to the exchange, without the Enrollment Service.
Usage:
    python send_events.py 20            # 20 enrollment events
    python send_events.py 3 --poison    # 3 events, then one broken message
"""
import sys

import pika

from messaging import EXCHANGE, connect, declare, publish

count = int(sys.argv[1]) if len(sys.argv) > 1 else 10
codes = ["BSWE4321", "BSWE4123", "BSWE3311"]

with connect() as conn:                    # make sure the queue exists before we publish
    declare(conn.channel(), "notifications", "enrollment.*")

for n in range(1, count + 1):
    mid = publish("enrollment.created", {"student_id": f"1202{n:05d}", "course_code": codes[n % 3]})
    print(f"published event {n:>3}: {mid[:8]}")

if "--poison" in sys.argv:
    with connect() as conn:
        conn.channel().basic_publish(EXCHANGE, "enrollment.created", body=b"{this is not JSON",
                                     properties=pika.BasicProperties(delivery_mode=2))
    print("published one poison message")
