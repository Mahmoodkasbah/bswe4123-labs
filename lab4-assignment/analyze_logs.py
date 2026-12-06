"""Parse service logs and print retry stats, percentiles, and a sample trail."""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path


def load_json_lines(file_path):
    records = []
    for line in Path(file_path).read_text(encoding="utf-8").splitlines():
        if line.startswith("{"):
            records.append(json.loads(line))
    return records


def get_percentile(vals, pct):
    ordered = sorted(vals)
    idx = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[idx]


sched_path = sys.argv[1] if len(sys.argv) > 1 else "scheduler.log"
book_path = sys.argv[2] if len(sys.argv) > 2 else "booking.log"
sched_logs = load_json_lines(sched_path)
book_logs = load_json_lines(book_path)

retry_counts = defaultdict(int)
for entry in sched_logs:
    if entry["message"] == "retrying call":
        retry_counts[entry["request_id"]] += 1

exam_reqs = [
    entry for entry in sched_logs
    if entry["message"] == "request" and entry["method"] == "POST" and entry["path"] == "/exams"
]
succeeded = [entry for entry in exam_reqs if entry["status"] in (200, 201)]
recovered = [entry for entry in succeeded if retry_counts[entry["request_id"]] > 0]
durations = [entry["duration_ms"] for entry in exam_reqs]
fail_codes = sorted({entry["status"] for entry in exam_reqs if entry["status"] not in (200, 201)})

print(f"POST /exams requests:             {len(exam_reqs)}")
print(f"Succeeded:                        {len(succeeded)}")
print(f"Succeeded only after a retry:     {len(recovered)}")
print(f"Succeeded at the first try:       {len(succeeded) - len(recovered)}")
print(f"Failed:                           {len(exam_reqs) - len(succeeded)}  {fail_codes}")
print(f"Retries in total:                 {sum(retry_counts.values())}")
print(f"p50 of POST /exams:               {get_percentile(durations, 50):.1f} ms")
print(f"p95 of POST /exams:               {get_percentile(durations, 95):.1f} ms")

if recovered:
    mid_idx = len(recovered) // 2
    sample_id = sorted(recovered, key=lambda entry: retry_counts[entry["request_id"]])[mid_idx]["request_id"]
    print(f"\nTrail of request {sample_id} ({retry_counts[sample_id]} retries), both services, in time order:")
    combined = sorted((entry for entry in sched_logs + book_logs if entry["request_id"] == sample_id),
                      key=lambda entry: entry["time"])
    for entry in combined:
        extra_data = {
            k: v for k, v in entry.items()
            if k not in ("time", "level", "service", "request_id", "message")
        }
        print(f"{entry['time'][11:]}  {entry['service']:<9} {entry['level']:<7} {entry['message']:<27} {extra_data}")