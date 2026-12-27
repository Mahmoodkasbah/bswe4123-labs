# timetable.py - keeps the list of exams per day in timetable.json
# it has its own queue, so it gets every exam.scheduled event
#
#   TIMETABLE_FAIL_RATE  share of updates that fail for a moment (default 0)

import json
import os
import random

from messaging import TemporaryError, consume

FILE = "timetable.json"
FAIL_RATE = float(os.getenv("TIMETABLE_FAIL_RATE", "0"))


def load():
    if not os.path.exists(FILE):
        return {"days": {}, "handled_ids": []}
    with open(FILE) as f:
        return json.load(f)


def save(data):
    # write to a new file then replace, so a crash never leaves half a file
    with open(FILE + ".tmp", "w") as f:
        json.dump(data, f, indent=2)
    os.replace(FILE + ".tmp", FILE)


def already_done(message_id):
    return message_id in load()["handled_ids"]


def add_exam(event):
    if random.random() < FAIL_RATE:
        raise TemporaryError("timetable file is busy")
    data = load()
    row = {"exam_id": event["exam_id"], "slot": event["slot"], "room": event["room"],
           "students": event["students"]}
    day = data["days"].setdefault(event["date"], [])
    day.append(row)
    day.sort(key=lambda r: (r["slot"], r["room"]))
    data["handled_ids"].append(event["message_id"])   # the row and the id are saved together
    save(data)


consume("timetable", "exam.scheduled", "timetable", add_exam, already_done)
