# bswe4123-labs

BSWE 4123 - Distributed Software Systems Lab

**Name:** محمود كسبة

**Student ID:** 120220219

**Instructor:** Esraa Ferwana

This repository has my weekly labs and lab assignments for BSWE 4123, written in Python with FastAPI, httpx, RabbitMQ and Docker.

* **lab1:** I set up the environment, ran a first service and client, and tested latency and partial failure.
* **lab1-assignment:** A health monitor that checks three services every 2 seconds and shows each one as UP, SLOW or DOWN.
* **lab2:** A REST Courses Service with GET, POST, PUT and DELETE, with tests for idempotency.
* **lab2-assignment:** A Room Booking Service. Bookings can't overlap, and they are safe to retry because they use PUT.
* **lab3:** An Enrollment Service that calls the Courses Service, with timeouts, clear errors and parallel calls using threads.
* **lab3-assignment:** An Exam Scheduler that books the smallest free room by calling the Booking Service, with retries and backoff.
* **lab4:** Stricter validation, one error format for all services, JSON logs and a request id that follows a request across services.
* **lab4-assignment:** The same logs, request ids and error format added to the exam system, and the logs used to find slow calls.
* **lab5:** A command-line client that retries only safe requests, and an Idempotency-Key so a retried POST is done only once.
* **lab5-assignment:** A client for the Exams Office that schedules a batch of exams from a CSV file. Running it twice books nothing twice.
* **lab6:** RabbitMQ: the Enrollment Service publishes an event, and notification workers share a queue, retry, and send failed messages to a dead-letter queue.
* **lab6-assignment:** Exam events: after a booking, a notifier and a timetable get every event. Nothing is lost or done twice when a worker stops.
* **lab7:** The whole system in Docker Compose: one image, health checks, startup order, service names and several copies of a service.
* **lab7-assignment:** The exam system started with one command, with health checks, consumers that wait for RabbitMQ, and scaling tests.

Each folder has its own README with the results.
