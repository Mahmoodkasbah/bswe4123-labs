"""Test status codes for POST /exams."""
import json
import random
import sys
import time

import httpx

BOOKING = "http://localhost:8000"
SCHEDULER = "http://localhost:8003"
ROOMS = [("A101", 40), ("B205", 30), ("C301", 60), ("HALL1", 150)]


def show(label, r, elapsed):
    print(f"\n{label}")
    print(f"  status: {r.status_code} | time: {elapsed:.2f}s | request_id: {r.headers.get('X-Request-ID')}")
    print(" ", json.dumps(r.json(), ensure_ascii=False))


def send_exam(client, label, payload):
    t0 = time.perf_counter()
    res = client.post(f"{SCHEDULER}/exams", json=payload)
    show(label, res, time.perf_counter() - t0)


def make_exam(exam_id, students=35, start=9, end=11, day="2027-01-10", course="BSWE4321"):
    return {
        "exam_id": exam_id,
        "course_code": course,
        "day": day,
        "start_hour": start,
        "end_hour": end,
        "students": students,
    }


with httpx.Client(timeout=60) as client:
    if len(sys.argv) > 1 and sys.argv[1] == "one":
        rand_id = f"EX{random.randint(1000, 9999)}"
        send_exam(client, "Single valid exam", make_exam(rand_id, day="2027-02-01"))
        sys.exit()

    for room_id, capacity in ROOMS:
        client.post(f"{BOOKING}/rooms", json={"room_id": room_id, "building": "Main", "capacity": capacity})

    send_exam(client, "Valid exam", make_exam("EX0001"))
    send_exam(
        client,
        "Invalid input (multiple errors)",
        make_exam("E1", students=0, start=12, end=10, day="2025-01-01", course="bswe"),
    )
    send_exam(client, "No room large enough", make_exam("EX0002", students=200))
    send_exam(client, "Duplicate exam", make_exam("EX0001"))