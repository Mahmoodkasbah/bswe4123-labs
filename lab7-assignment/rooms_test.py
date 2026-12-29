# rooms_test.py - can the Room Booking Service run as 3 copies?
# run it inside a container, after: docker compose up -d --scale rooms=3
#   docker compose exec exams python rooms_test.py

import httpx

URL = "http://rooms:8001"
booking = {"exam_id": "TEST1234-FIN", "room": "A101", "date": "2027-02-01", "slot": 1}

print("Booking the SAME room, day and slot 6 times (a new connection each time):")
for n in range(1, 7):
    with httpx.Client() as client:          # new connection -> the name is looked up again
        reply = client.post(f"{URL}/bookings", json=booking)
    print(f"  try {n}: {reply.status_code}")

print("\nWho answered, and how many bookings each copy has:")
for _ in range(6):
    with httpx.Client() as client:
        print("  ", client.get(f"{URL}/health/ready").json())
