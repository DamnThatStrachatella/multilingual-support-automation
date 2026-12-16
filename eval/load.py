"""Bounded local HTTP smoke test. Never accepts an external target."""

import argparse
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import ProxyHandler, Request, build_opener

from support_agent.dashboard import DashboardServer


def run(requests=40, workers=4, max_p95_ms=2000):
    if type(requests) is not int or not 1 <= requests <= 100:
        raise ValueError("requests must be 1..100")
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError("workers must be 1..4")
    server = DashboardServer(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def send(_):
        start = time.perf_counter()
        request = Request(
            server.origin + "/api/status",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Origin": server.origin,
                "X-Demo-Token": server.token,
            },
        )
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                body = json.load(response)
                valid = response.status == 200 and body["status"]["model_calls"] == 0
        except (OSError, ValueError, KeyError):
            valid = False
        return valid, (time.perf_counter() - start) * 1000

    try:
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(send, range(requests)))
        elapsed = time.perf_counter() - started
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()
    latencies = sorted(ms for _, ms in results)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
    errors = sum(not ok for ok, _ in results)
    return {
        "scope": "local HTTP status endpoint, offline, not production capacity",
        "requests": requests,
        "workers": workers,
        "errors": errors,
        "p95_ms": round(p95, 2),
        "seconds": round(elapsed, 3),
        "threshold_p95_ms": max_p95_ms,
        "passed": errors == 0 and p95 <= max_p95_ms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=40)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    report = run(args.requests, args.workers)
    print(json.dumps(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
