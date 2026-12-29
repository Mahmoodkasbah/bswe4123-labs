# Lab Assignment 7 - The Exam System in One Command

**Name:** محمود كسبة

**Student ID:** 120220219

**Instructor:** Esraa Ferwana

## Start

```
docker compose up --build -d
```

Stop: `docker compose down`. Only the Exam Scheduler (port 8002) and the RabbitMQ page (port 15672) are published. I ran everything on Windows with Docker Desktop.

## Files

- `room_service.py`, `exam_service.py`: the two services from Assignments 5 and 6, now with `/health/live` and `/health/ready`.
- `messaging.py`: RabbitMQ code. The consumers wait for RabbitMQ with backoff (1, 2, 4 ... at most 30 s).
- `notifier.py`, `timetable.py`: the two consumers from Assignment 6. They write their files to the shared volume `/data`.
- `exams.py`, `make_exams.py`: the client and the CSV maker. The client reads its addresses from the environment, so it also runs inside the exams container.
- `rooms_test.py`: books the same room 6 times, to test rooms as 3 copies.
- `Dockerfile`, `.dockerignore`, `requirements.txt`, `compose.yaml`, `.env`.

## docker compose ps

```
NAME                          SERVICE     STATUS                        PORTS
lab7-assignment-exams-1       exams       Up About a minute (healthy)   0.0.0.0:8002->8002/tcp
lab7-assignment-notifier-1    notifier    Up About a minute
lab7-assignment-rabbitmq-1    rabbitmq    Up About a minute (healthy)   0.0.0.0:15672->15672/tcp
lab7-assignment-rooms-1       rooms       Up About a minute (healthy)
lab7-assignment-timetable-1   timetable   Up About a minute
```

The start order was right: rooms and rabbitmq became healthy first, and only then exams, notifier and timetable started:
```
Container lab7-assignment-rooms-1 Healthy
Container lab7-assignment-rabbitmq-1 Healthy
Container lab7-assignment-timetable-1 Started
Container lab7-assignment-notifier-1 Started
Container lab7-assignment-exams-1 Started
```

## Step 1 - Dockerfile

One image for all the services. The libraries are installed before the code is copied, so changing a `.py` file doesn't install them again. Only `.py` files and `requirements.txt` go into the image (`.dockerignore`), and the containers run as the user `app`, not root.

- Image size: **221 MB** on disk (53.4 MB content).
- First build: about 20 minutes, because my internet was slow (11 min to download python:3.12-slim and 8 min for pip install).
- Rebuild after changing one `.py` file: **7.1 s**. Only the code was copied again, the pip step was cached:
```
#10 [rooms 5/6] RUN pip install --no-cache-dir -r requirements.txt
#10 CACHED
#11 [rooms 6/6] COPY --chown=app *.py ./
#11 DONE 0.0s
```

## Step 3 - Health and startup order

- rooms and exams have `/health/live` (is the process running) and `/health/ready`. Ready for exams means the Room Booking Service answers.
- exams waits for rooms and rabbitmq to be `service_healthy`. notifier and timetable wait for rabbitmq.

**Stopping the Room Booking Service** (`docker compose stop rooms`). After 25 s exams was unhealthy, but still running:
```
lab7-assignment-exams-1   exams   Up 2 minutes (unhealthy)   0.0.0.0:8002->8002/tcp
```
A new exam got 503 from exams. The client tried 3 times and then showed unknown:
```
?  unknown - no answer, the exam may or may not be booked   [request 03bb01011bd4]
```

**Starting it again** (`docker compose start rooms`). After 25 s both were healthy again and the same exam worked:
```
lab7-assignment-exams-1   exams   Up 3 minutes (healthy)
lab7-assignment-rooms-1   rooms   Up 55 seconds (healthy)
OK 201  NEWX1234-FIN booked in A101 on 2027-01-20 slot 1   [request 6199441397cb]
```
The system recovered by itself, but the 30 bookings made before were lost, because rooms keeps them in memory. `exams.py check` showed only the new one:
```
1 bookings for 1 exams, exams booked twice: 0 []
```

**Consumers waiting for RabbitMQ** (`docker compose restart rabbitmq`). They didn't crash, they waited 1, 2, 4, 8 s and connected again without any restart:
```
notifier-3 | 20:00:36 [416768c80d30] RabbitMQ not reachable (ConnectionClosedByBroker), trying again in 1 s
notifier-3 | 20:00:37 [416768c80d30] RabbitMQ not reachable (AMQPConnectionError), trying again in 2 s
notifier-3 | 20:00:39 [416768c80d30] RabbitMQ not reachable (AMQPConnectionError), trying again in 4 s
notifier-3 | 20:00:43 [416768c80d30] RabbitMQ not reachable (AMQPConnectionError), trying again in 8 s
notifier-3 | 20:00:51 [416768c80d30] connected, waiting on 'exam_notifications'
timetable-1 | 20:00:51 [timetable] connected, waiting on 'timetable'
```

## Step 4 - Scaling

`docker compose up -d --scale notifier=3`, then 32 exams from `make_exams.py` (2 are wrong on purpose):
```
{'new': 30, 'replayed': 0, 'rejected': 2, 'unknown': 0}
```
Emails per notifier container:
```
     10 416768c80d30
     10 5cff492d6157
     10 d7258f49ed0e
```
The 30 exams were shared 10 / 10 / 10. The three notifiers read from the same queue, and each one takes one message at a time (prefetch 1), so RabbitMQ gives the messages to them in turn. The timetable has its own queue, so it got all 30.

**Can rooms run as 3 copies?** No. Each copy keeps its own bookings in its own memory, so the check "is this room already booked?" only looks at the copy that got the request.

`docker compose up -d --scale rooms=3`, then `docker compose exec exams python rooms_test.py`:
```
Booking the SAME room, day and slot 6 times (a new connection each time):
  try 1: 201
  try 2: 201
  try 3: 409
  try 4: 409
  try 5: 409
  try 6: 409

Who answered, and how many bookings each copy has:
   {'status': 'ready', 'container': 'a386badd993d', 'bookings': 1}
   {'status': 'ready', 'container': '66492d768f31', 'bookings': 1}
   ...
```
Room A101 on the same day and slot was booked **twice** (two 201), by two different copies. Each copy only knows its own booking. To run several copies, the bookings must be kept in one shared database, and the database must make sure a room and slot can only be booked once.