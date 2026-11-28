"""Lab Assignment 3 - create rooms in the Room Booking Service, then call the Exam Scheduler.

Usage:
    python test_scheduler.py            # create the rooms and run every test
    python test_scheduler.py rooms      # only create the rooms (after a restart)
    python test_scheduler.py one        # only time one POST /exams (Task 4)
"""
import sys
import time

import httpx

BOOKING = "http://localhost:8000"
SCHEDULER = "http://localhost:8003"

ROOMS = [
    {"room_id": "A101", "building": "Engineering", "capacity": 40},
    {"room_id": "B205", "building": "Science", "capacity": 30},
    {"room_id": "C301", "building": "Engineering", "capacity": 60},
    {"room_id": "HALL1", "building": "Main", "capacity": 150},
]


def exam(exam_id, students, start=9, end=11, day="2027-01-10"):
    return {"exam_id": exam_id, "course_code": "BSWE4321", "day": day,
            "start_hour": start, "end_hour": end, "students": students}


def create_rooms(client):
    for room in ROOMS:
        r = client.post(f"{BOOKING}/rooms", json=room)
        print(f"room {room['room_id']:<6} capacity {room['capacity']:>3}: {r.status_code}")


def post_exam(client, label, body):
    start = time.perf_counter()
    r = client.post(f"{SCHEDULER}/exams", json=body)
    seconds = time.perf_counter() - start
    print(f"{label:<46} -> {r.status_code} in {seconds:5.2f} s  {r.text}")
    return r


with httpx.Client(timeout=120.0) as client:
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "rooms"):
        print("--- Rooms in the Room Booking Service ---")
        create_rooms(client)
    if mode == "one":
        post_exam(client, f"POST /exams (E{int(time.time())}, 35 students)",
                  exam(f"E{int(time.time())}", 35))
    if mode == "all":
        print("\n--- Exams ---")
        post_exam(client, "E1: 35 students, 9-11 (smallest is A101)", exam("E1", 35))
        post_exam(client, "E2: 35 students, 9-11 (A101 busy -> C301)", exam("E2", 35))
        post_exam(client, "E3: 25 students, 9-11 (B205)", exam("E3", 25))
        post_exam(client, "E4: 35 students, 10-12 (only HALL1 left)", exam("E4", 35, 10, 12))
        post_exam(client, "E5: 35 students, 9-11 (no free room)", exam("E5", 35))
        post_exam(client, "E6: 500 students (no room large enough)", exam("E6", 500, 14, 16))
        post_exam(client, "E1 sent again (same exam)", exam("E1", 35))
        count = sum(1 for b in client.get(f"{BOOKING}/rooms/A101/bookings").json())
        print(f"\nBookings in A101 now: {count} (E1 only once)")
