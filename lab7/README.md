# Lab 7 - Docker Compose

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

Run: `docker compose up --build -d`   Stop: `docker compose down`

## Read the code

1. Inside a container, localhost is the container itself. `courses` is the service name, and Compose's DNS gives its address.
2. Compose waits until the health check passes, not only until the container starts. Rabbitmq is healthy when `rabbitmq-diagnostics -q ping` works.
3. Live only checks that the process is running. If it also called Courses, Docker would restart enrollment every time Courses is down, and that doesn't fix anything.
4. Nobody calls the notifier. It connects out to RabbitMQ by itself.

## Experiment 1

```
(paste docker compose ps)
```
- Order: rabbitmq and courses started first. Enrollment waited for both to be healthy, because it needs them. The notifier waited for rabbitmq.
- First build: (time). Image size: (size).
- Notifier line: `(paste)`. The worker name is the container id, from `socket.gethostname()`.

## Experiment 2

```
(paste resolve.py output)
```
- localhost inside enrollment is 127.0.0.1, the container itself.
- The same addresses are in `docker network inspect lab7_default`. Docker's DNS (127.0.0.11) answers the lookups.
- `http://courses:8001` doesn't open on my laptop, because the name only exists inside the Docker network. `http://localhost:8001` works because port 8001 is published.

## Experiment 3

- Without health order, the notifier started before RabbitMQ was ready, crashed, and was restarted until it connected. Restart count: (number). Relying on restarts is bad because the logs fill with errors and a real crash looks the same.
- When courses stopped, enrollment became unhealthy after about (seconds). `POST /enrollments` returned 503.
- `uni.py` shows UNKNOWN because `call()` treats 503 as a failed attempt and retries. After 3 tries it returns None.

## Experiment 4

- 9 emails: (paste counts). The workers share one queue and each takes one message at a time, so the work is split between them.
- `courses` resolves to (number) addresses.
```
(paste seed_courses.py output)
```
- Each copy keeps its courses in its own memory. The PUT reached one copy only, so the other copies answer 404. The "Who answered" lines show different containers. To run several copies, the courses must be in a shared database.

## Challenge

1. Before: (time). `COPY . .` and `pip install` ran again, because the files changed. The new Dockerfile installs the libraries first, copies only `.py` files and runs as user `app`. After: (time).
2. The settings are in `.env`, and the services use `env_file`. I checked with `docker compose config`.
3. The notifier now tries again after 1, 2, 4, 8 ... seconds (at most 30):
```
(paste notifier logs)
```
