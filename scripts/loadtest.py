"""Load test and spatial benchmark.

python scripts/loadtest.py --url http://127.0.0.1:8000 --seconds 15 --clients 24
Every simulated client roams between random views. Raise RATE_LIMIT_PER_MINUTE on the server first, or most replies are 429.
"""

import argparse
import asyncio
import random
import statistics
import time

import httpx

CITIES = [(51.5, -0.1), (40.7, -74), (34, -118.2), (60.2, 24.9), (1.35, 103.8), (22.3, 114.2), (48.9, 2.3), (-33.9, 151.2), (35.7, 139.7), (19.4, -99.1)]


def view(rng: random.Random) -> tuple[str, dict]:
    lat, lng = rng.choice(CITIES)
    zoom = rng.choice([1, 2, 3, 4, 6, 8, 10, 12, 14])
    w = min(360 / 2**zoom * 2.8, 360)
    lng, lat = lng + rng.uniform(-w, w) / 3, max(-70, min(70, lat + rng.uniform(-w, w) / 8))
    if zoom < 3:  # as the web client does
        return f"z{zoom}", {"bbox": "-180,-90,180,90", "zoom": zoom}
    box = [-180, -85, 180, 85] if w >= 300 else [lng - w / 2, max(lat - w / 4, -85), lng + w / 2, min(lat + w / 4, 85)]
    return f"z{zoom}", {"bbox": ",".join(f"{b:.4f}" for b in box), "zoom": zoom}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--clients", type=int, default=24)
    args = ap.parse_args()
    cold: dict[str, list[float]] = {}
    warm, codes, biggest = [], {}, 0
    async with httpx.AsyncClient(base_url=f"{args.url}/api/v1", timeout=30, limits=httpx.Limits(max_connections=args.clients)) as http:
        print("records indexed:", (await http.get("/statistics")).json()["observations"])
        # One client, no contention: what a single cold query costs per zoom level.
        rng = random.Random(1)
        for _ in range(60):
            z, p = view(rng)
            r = await http.get("/observations/viewport", params=p)
            if r.headers.get("x-cache") == "miss":
                cold.setdefault(z, []).append(r.elapsed.total_seconds() * 1000)
        print("cold query, one client, median ms:", {z: round(statistics.median(v)) for z, v in sorted(cold.items(), key=lambda i: int(i[0][1:]))})

        stop = time.monotonic() + args.seconds

        async def client(seed: int):
            nonlocal biggest
            rng = random.Random(seed)
            while time.monotonic() < stop:
                _, p = view(rng)
                r = await http.get("/observations/viewport", params=p)
                codes[r.status_code] = codes.get(r.status_code, 0) + 1
                if r.status_code == 200:
                    warm.append(r.elapsed.total_seconds() * 1000)
                    biggest = max(biggest, len(r.content))
                await asyncio.sleep(rng.uniform(0, 0.05))
        await asyncio.gather(*(client(s) for s in range(args.clients)))
    if not warm:
        raise SystemExit(f"no successful replies: {codes}")
    q = statistics.quantiles(warm, n=100)
    print(f"load, {args.clients} clients for {args.seconds:.0f} s: {len(warm) / args.seconds:.0f} req/s, p50 {q[49]:.0f} ms, p95 {q[94]:.0f} ms, p99 {q[98]:.0f} ms")
    print("status codes:", codes, "| largest reply:", biggest // 1024, "kB before compression")


asyncio.run(main())
