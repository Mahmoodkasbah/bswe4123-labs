# reads the JSON logs
#   python analyze_logs.py client.log exams.log rooms.log            -> p50 / p95 of each request
#   python analyze_logs.py client.log exams.log rooms.log --id <id>  -> all lines of one request id

import argparse
import json

parser = argparse.ArgumentParser()
parser.add_argument("files", nargs="+")
parser.add_argument("--id")
args = parser.parse_args()

lines = []
for name in args.files:
    with open(name, encoding="utf-8") as f:
        for l in f:
            if l.strip():
                lines.append(json.loads(l))
lines.sort(key=lambda e: e["time"])


def percentile(values, p):
    values = sorted(values)
    i = round(p / 100 * (len(values) - 1))
    return values[i]


if args.id:
    for e in lines:
        if e["request_id"] == args.id:
            rest = {k: v for k, v in e.items() if k not in ("time", "level", "service", "request_id", "message")}
            print(e["time"][11:], e["service"].ljust(7), e["level"].ljust(7), e["message"].ljust(20), rest)
else:
    groups = {}
    for e in lines:
        if e["message"] == "request" and e.get("status") in (200, 201):
            path = e["path"]
            if path.startswith("/rooms/"):
                path = "/rooms/{id}"
            name = (e["service"], e["method"] + " " + path)
            groups.setdefault(name, []).append(e["duration_ms"])
    print("service   request              count   p50 ms   p95 ms")
    for (service, req), d in sorted(groups.items()):
        print(f"{service:<9} {req:<20} {len(d):>5} {percentile(d, 50):>8} {percentile(d, 95):>8}")
