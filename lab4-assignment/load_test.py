"""Send exam requests to the scheduler and count status codes."""
import sys
from collections import Counter
from datetime import date, timedelta

import httpx

SCHEDULER_URL = "http://localhost:8003"
total = int(sys.argv[1]) if len(sys.argv) > 1 else 50
start_day = date.today() + timedelta(days=60)
counts = Counter()

with httpx.Client(timeout=60) as client:
    for n in range(1, total + 1):
        payload = {
            "exam_id": f"EX{1000 + n}",
            "course_code": "BSWE4321",
            "day": (start_day + timedelta(days=n)).isoformat(),
            "start_hour": 9,
            "end_hour": 11,
            "students": 35,
        }
        resp = client.post(f"{SCHEDULER_URL}/exams", json=payload)
        counts[resp.status_code] += 1
        print(f"{payload['exam_id']}: {resp.status_code} | req_id={resp.headers.get('X-Request-ID')}")

print("\nSummary:", dict(counts))