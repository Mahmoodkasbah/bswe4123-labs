"""Lab 7 - from inside a container, create courses through the name "courses" and check them.
Usage: docker compose exec enrollment python seed_courses.py
"""
import httpx

codes = ["BSWE4321", "BSWE4123", "BSWE3311", "BSWE3420", "BSWE2210"]

for code in codes:
    reply = httpx.put(f"http://courses:8001/courses/{code}",
                      json={"code": code, "title": f"Course {code}", "credits": 3, "capacity": 40})
    print(f"PUT {code}: {reply.status_code}")

print("\nAsking for each course 3 times:")
for code in codes:
    answers = []
    for _ in range(3):
        with httpx.Client() as client:      # a new connection each time, so a new lookup
            answers.append(client.get(f"http://courses:8001/courses/{code}").status_code)
    print(f"GET {code}: {answers}")

print("\nWho answered:")
for _ in range(6):
    with httpx.Client() as client:
        print("  ", client.get("http://courses:8001/health/ready").json())
