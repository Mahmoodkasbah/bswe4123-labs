# notifier.py - "emails" the students of the course for every exam.scheduled event
# run two copies to share the work:   WORKER=A python notifier.py
#
#   NOTIFY_DELAY      seconds to send one email (default 0.3)
#   NOTIFY_FAIL_RATE  share of emails that fail for a moment (default 0)
#   CRASH_AFTER_SEND  crash after email number N, before the ack (to test duplicates)

import os
import random
import socket
import time
from datetime import datetime

from messaging import TemporaryError, consume

WORKER = os.getenv("WORKER", socket.gethostname())   # in a container: the container id
DELAY = float(os.getenv("NOTIFY_DELAY", "0.3"))
FAIL_RATE = float(os.getenv("NOTIFY_FAIL_RATE", "0"))
CRASH_AFTER = int(os.getenv("CRASH_AFTER_SEND", "0"))
OUTBOX = "outbox.log"
DONE_FILE = "notifier_ids.txt"     # message ids already emailed, shared by all notifier copies

done = set()
sent = 0


def already_done(message_id):
    if message_id not in done and os.path.exists(DONE_FILE):
        with open(DONE_FILE) as f:      # read again, the other copy may have sent it
            done.update(line.strip() for line in f)
    return message_id in done


def send_email(event):
    global sent
    time.sleep(DELAY)
    if random.random() < FAIL_RATE:
        raise TemporaryError("mail server not answering")
    course = event["exam_id"].split("-")[0]
    with open(OUTBOX, "a") as f:
        f.write(f"{datetime.now():%H:%M:%S} {WORKER} {event['message_id']} to the {event['students']} "
                f"students of {course}: {event['exam_id']} on {event['date']} slot {event['slot']} in {event['room']}\n")
    # remember the id right after sending, before the ack
    done.add(event["message_id"])
    with open(DONE_FILE, "a") as f:
        f.write(event["message_id"] + "\n")
    sent += 1
    if sent == CRASH_AFTER:
        print(f"[{WORKER}] CRASH after sending, before the ack", flush=True)
        os._exit(1)


consume("exam_notifications", "exam.scheduled", WORKER, send_email, already_done)
