# bswe4123-labs

# BSWE 4123 - Distributed Software Systems Lab

**Name:** محمود كسبة

**Student ID:** 120220219

**Instructor:** Esraa Ferwana

This repository has my weekly labs and lab assignments for BSWE 4123, written in Python with FastAPI and httpx.

- **lab1:** I set up the environment, ran a first service and client, and tested latency and partial failure.
- **lab1-assignment:** A health monitor that checks three services every 2 seconds and shows each one as UP, SLOW or DOWN.
- **lab2:** A REST Courses Service with GET, POST, PUT and DELETE, with tests for idempotency.
- **lab2-assignment:** A Room Booking Service. Bookings can't overlap, and they are safe to retry because they use PUT.
- **lab3:** An Enrollment Service that calls the Courses Service, with timeouts, clear errors and parallel calls using threads.
- **lab3-assignment:** An Exam Scheduler that books the smallest free room by calling the Booking Service, with retries and backoff.

Each folder has its own README with the results.
