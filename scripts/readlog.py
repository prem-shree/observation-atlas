"""Pretty-print JSON log lines: python scripts/readlog.py < worker.log"""
import json
import sys

for line in sys.stdin:
    try:
        d = json.loads(line)
    except ValueError:
        print(line.rstrip()[:300])
        continue
    head = f"{d.pop('ts')[11:19]} {d.pop('level'):7} {d.pop('msg')}"
    d.pop("logger", None)
    exc = d.pop("exc", None)
    print(head, " ".join(f"{k}={v}" for k, v in d.items() if v not in (None, 0, {})))
    if exc:
        print(exc[-600:])
