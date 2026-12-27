# checks that every booked exam is in timetable.json exactly once
# (the booked exams come from GET /bookings of the Room Booking Service)

import json

import httpx

booked = [b["exam_id"] for b in httpx.get("http://localhost:8001/bookings").json()]
with open("timetable.json") as f:
    data = json.load(f)

rows = [r["exam_id"] for day in data["days"].values() for r in day]
missing = [e for e in booked if e not in rows]
twice = sorted({e for e in rows if rows.count(e) > 1})
extra = [e for e in rows if e not in booked]

print(f"booked exams: {len(booked)}, rows in timetable: {len(rows)}, days: {len(data['days'])}")
print(f"missing: {len(missing)} {missing}")
print(f"more than once: {len(twice)} {twice}")
print(f"in timetable but not booked: {len(extra)} {extra}")
