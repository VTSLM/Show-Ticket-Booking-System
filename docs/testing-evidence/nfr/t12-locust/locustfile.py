"""TicketFlow read-only load test (T12). GET requests only: no login, no bookings, no payments.
Stages: 5 users (2 min) -> 10 users (2 min) -> 25 users (2 min), then stop.
Every request is also written to t12-requests.csv with the number of users at that moment,
so summarize.py can report each stage separately."""
import csv, os, time
from locust import HttpUser, LoadTestShape, between, events, task

API = os.environ.get("TF_API", "https://ticketflow-backend.wittycliff-c9bcd275.uaenorth.azurecontainerapps.io")
WEB = os.environ.get("TF_WEB", "https://show-ticket-booking-system.vercel.app")
# (end second, users). SMOKE=1 runs a single user for 30 s to check the setup.
# STAGES="50:120,100:120" sets users:seconds per stage for a bigger run.
def _stages():
    if os.environ.get("SMOKE"):
        return [(30, 1)]
    spec = os.environ.get("STAGES")
    if not spec:
        return [(120, 5), (240, 10), (360, 25)]
    out, end = [], 0
    for part in spec.split(","):
        users, secs = part.split(":")
        end += int(secs)
        out.append((end, int(users)))
    return out
STAGES = _stages()
REQ_TIMEOUT = float(os.environ.get("TF_TIMEOUT", "30"))  # seconds; a slower reply counts as a failure
STOP_FAIL_RATIO = float(os.environ.get("STOP_FAIL_RATIO", "0.10"))  # safety stop

_out = open(os.environ.get("TF_OUT", "t12-requests.csv"), "w", newline="")
_w = csv.writer(_out)
_w.writerow(["time", "users", "name", "ms", "status", "ok"])
_runner = None


@events.init.add_listener
def _init(environment, **_):
    global _runner
    _runner = environment.runner


@events.request.add_listener
def _record(request_type, name, response_time, response_length, response=None, exception=None, **_):
    users = _runner.user_count if _runner else 0
    status = getattr(response, "status_code", 0)
    _w.writerow([round(time.time(), 3), users, name, round(response_time), status, exception is None and status == 200])
    _out.flush()


class Visitor(HttpUser):
    host = API
    wait_time = between(1, 3)  # think time between pages

    def _get(self, url, name):
        with self.client.get(url, name=name, catch_response=True, timeout=REQ_TIMEOUT,
                             headers={"User-Agent": "TicketFlow-NFR-Locust-T12"}) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}")
        self.wait()  # 1-3 s pause before the next page, like a person reading

    @task
    def journey(self):
        self._get("/api/browse/shows", "01 Browse all shows")
        self._get("/api/browse/cities", "02 City list")
        self._get("/api/browse/shows?search=dune", "03 Search 'dune'")
        self._get("/api/browse/events/ffe9ae24-62e3-5b97-8cab-78e1d15e2e1f", "04 Event page data (Dune)")
        self._get("/api/seats/03e10b8f-309a-59ba-b4c3-18ff5fa1f7b1/map", "05 Seat map cinema (Dune)")
        self._get("/api/seats/851e94e7-1991-503e-92b0-aa69f3afaa43/map", "06 Seat map arena (Indie Express)")
        self._get("/api/reviews/events/82a7db83-6fe3-55ae-8e25-196604b40719", "07 Reviews (Interstellar)")
        self._get("/api/reviews/critics/top-rated", "08 Top rated by critics")
        self._get("/health", "09 Health")
        self._get(WEB + "/browse", "10 Browse page HTML (Vercel)")


class Stages(LoadTestShape):
    _mark = (0.0, 0, 0)  # (time, requests, failures) at the last check

    def tick(self):
        t = self.get_run_time()
        # Safety stop: if more than STOP_FAIL_RATIO of the requests in the last 20 s failed, end the test
        total = self.runner.stats.total
        t0, r0, f0 = self._mark
        if t - t0 >= 20:
            dr, df = total.num_requests - r0, total.num_failures - f0
            self._mark = (t, total.num_requests, total.num_failures)
            if dr >= 20 and df / dr > STOP_FAIL_RATIO:
                print(f"SAFETY STOP at {t:.0f}s: {df}/{dr} requests failed in the last 20 s")
                return None
        for end, users in STAGES:
            if t < end:
                return users, users  # spawn rate = users per second
        return None  # stop after the last stage
