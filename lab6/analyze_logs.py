"""Log analyzer (from Lab 4/5).

    python analyze_logs.py client.log enrollment.log courses.log            -> p50/p95 per service and request
    python analyze_logs.py client.log enrollment.log courses.log --id <id>  -> the trail of one request id
"""
import argparse
import json
from collections import defaultdict

parser = argparse.ArgumentParser()
parser.add_argument("files", nargs="+")
parser.add_argument("--id")
args = parser.parse_args()

lines = []
for name in args.files:
    with open(name, encoding="utf-8") as f:
        lines += [json.loads(line) for line in f if line.strip()]
lines.sort(key=lambda e: e["time"])


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


if args.id:
    trail = [e for e in lines if e.get("request_id") == args.id]
    for e in trail:
        extra = {k: v for k, v in e.items() if k not in ("time", "level", "service", "request_id", "message")}
        print(f"{e['time'][11:]}  {e['service']:<10} {e['level']:<7} {e['message']:<22} {json.dumps(extra)}")
    print(f"\n{len(trail)} lines in {len({e['service'] for e in trail})} services")
else:
    groups = defaultdict(list)
    for e in lines:
        if e["message"] == "request" and "duration_ms" in e:
            groups[(e["service"], f"{e['method']} {e['path']}")].append(e["duration_ms"])
    print(f"{'service':<12}{'request':<28}{'count':>7}{'p50 ms':>10}{'p95 ms':>10}")
    for (service, req), d in sorted(groups.items()):
        print(f"{service:<12}{req:<28}{len(d):>7}{pct(d, 50):>10.1f}{pct(d, 95):>10.1f}")
