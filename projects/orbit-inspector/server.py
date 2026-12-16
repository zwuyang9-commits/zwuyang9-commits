"""Run a local inspection dashboard and record each station visit."""
import argparse
import json
import random
import sys
import threading
import uuid
import time
from collections import Counter, deque
from dataclasses import asdict, replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from archive import Archive
from history import History, csv_snapshot
from limits import triggered_limits, validate_limits
from incidents import Incidents
from mission import Baseline, DEFAULT_LAYOUT, Layout, plan
from mission_report import render_report
from review import compare_reports, comparison_csv, route_review, trace_csv

PAGE = Path(__file__).with_name("dashboard.html")


class Simulation:
    def __init__(self, anomaly_station=DEFAULT_LAYOUT.anomaly_station):
        self.anomaly_station = anomaly_station
        self.anomaly_enabled = True
        self.random = random.Random(42)

    def read(self, station=None):
        hot = self.anomaly_enabled and station is not None and station == self.anomaly_station
        return (self.random.gauss(29 if hot else 22, 0.4),
                self.random.gauss(63 if hot else 47, 1.5))


class BME280:
    def __init__(self, address):
        import adafruit_bme280.basic
        import board

        self.sensor = adafruit_bme280.basic.Adafruit_BME280_I2C(
            board.I2C(), address=address
        )

    def read(self, station=None):
        return self.sensor.temperature, self.sensor.relative_humidity


class Mission:
    def __init__(self, source, mode, baseline, log, layout=DEFAULT_LAYOUT, paused=False,
                 threshold=3.0):
        self.source = source
        self.mode = mode
        self.baseline = baseline
        self.threshold = threshold
        self.history = History(log)
        self.lock = threading.RLock()
        self.archive = Archive(log.with_suffix(log.suffix + ".missions"))
        self.paused = paused
        self.reset(layout, *plan(layout))

    def reset(self, layout, path, arrivals):
        self.layout = layout
        self.path, self.arrivals = path, arrivals
        if isinstance(self.source, Simulation):
            self.source.anomaly_station = layout.anomaly_station
            self.source.anomaly_enabled = True
        self.session_id = uuid.uuid4().hex[:12]
        self.title = ""
        self.started_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        self.incidents = Incidents()
        self.recent_trace = deque(maxlen=200)
        self.alert_reasons = Counter()
        self.metrics = {station: {"samples": 0, "alerts": 0, "max_score": None, "failures": 0}
                        for station in layout.stations}
        self.index = -1
        self.completed_patrols = 0
        self.round_target = None
        self.target_reached_at = None
        self.archive_error = None
        self.error = None

    def step(self, single=False):
        with self.lock:
            if self.paused != single or self.target_reached_at:
                return False
            self.index = 1 if self.index == len(self.path) - 1 else self.index + 1
            if self.index == len(self.path) - 1:
                self.completed_patrols += 1
            station = self.arrivals.get(self.index)
            if station is not None:
                self.record(station)
            if self.completed_patrols == self.round_target:
                self.paused = True
                self.target_reached_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                try:
                    self.save_report(include_empty=True)
                except OSError:
                    self.archive_error = "已达到目标轮数，自动存档失败。可在任务档案中重试。"
            return True

    def record(self, station):
        try:
            temperature, humidity = self.source.read(station)
            score = self.baseline.score(temperature, humidity)
            bounds = self.layout.bounds.get(station, {})
            reasons = triggered_limits(bounds, temperature, humidity)
            if score >= self.threshold:
                reasons.insert(0, "baseline")
            event = {
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "station": station, "temperature": round(temperature, 2),
                "humidity": round(humidity, 2), "score": round(score, 2),
                "anomaly": bool(reasons), "mode": self.mode,
                "reasons": reasons, "bounds": bounds.copy(),
            }
            self.history.append(event)
            round_number = self.completed_patrols + (self.index < len(self.path) - 1)
            self.recent_trace.append(dict(event, step=self.index, round=round_number))
            self.incidents.observe(event)
            self.alert_reasons.update(reasons)
            metrics = self.metrics[station]
            metrics["max_score"] = max(metrics["max_score"] or 0, event["score"])
            metrics["samples"] += 1
            metrics["alerts"] += event["anomaly"]
            self.error = None
        except (OSError, RuntimeError, ValueError) as error:
            self.metrics[station]["failures"] += 1
            self.error = str(error)

    def recent_readings(self):
        with self.lock:
            return [event for event in self.history.recent if event["mode"] == self.mode]

    def report(self):
        with self.lock:
            return dict(
                session=self.session_id, title=self.title, started_at=self.started_at, mode=self.mode,
                completed_patrols=self.completed_patrols, round_target=self.round_target,
                target_reached_at=self.target_reached_at,
                samples=sum(metric["samples"] for metric in self.metrics.values()),
                alerts=sum(metric["alerts"] for metric in self.metrics.values()),
                failures=sum(metric["failures"] for metric in self.metrics.values()),
                incidents=self.incidents.snapshot(), baseline=asdict(self.baseline),
                threshold=self.threshold, last_step=self.index,
                trace=list(self.recent_trace), alert_reasons=dict(self.alert_reasons),
                route={"path": self.path, "arrivals": list(self.arrivals.items())},
                layout=self.layout.as_config(),
                stations={name: metric.copy() for name, metric in self.metrics.items()},
            )

    def load_layout(self, layout):
        path, arrivals = plan(layout)
        with self.lock:
            if not self.paused:
                return False
            self.save_report()
            self.reset(layout, path, arrivals)
            return True

    def save_report(self, include_empty=False):
        with self.lock:
            report = self.report()
            if include_empty or report["samples"]:
                self.archive.save(report)
                self.archive_error = None
            return report["session"]

    def layout_config(self):
        with self.lock:
            return self.layout.as_config()

    def acknowledge(self, session, incident_id):
        with self.lock:
            return session == self.session_id and self.incidents.acknowledge(incident_id)

    def set_injection(self, enabled):
        with self.lock:
            if not isinstance(self.source, Simulation) or self.layout.anomaly_station is None:
                return False
            self.source.anomaly_enabled = enabled
            return True

    def set_title(self, session, title):
        with self.lock:
            if session != self.session_id:
                return False
            self.title = title
            return True

    def set_round_target(self, session, rounds):
        with self.lock:
            if session != self.session_id:
                return False
            if rounds is not None and rounds <= self.completed_patrols:
                raise ValueError("Target must exceed the number of completed rounds")
            self.round_target = rounds
            self.target_reached_at = None
            return True

    def set_paused(self, paused):
        with self.lock:
            if self.target_reached_at and not paused:
                return False
            self.paused = paused
            return True

    def set_station_bounds(self, session, station, bounds):
        with self.lock:
            if session != self.session_id:
                return False
            if station not in self.layout.stations:
                raise ValueError("Unknown station")
            updated = self.layout.bounds.copy()
            if bounds:
                updated[station] = bounds
            else:
                updated.pop(station, None)
            self.layout = replace(self.layout, bounds=updated)
            return True

    def remaining_steps(self):
        if self.round_target is None:
            return None
        remaining = self.round_target - self.completed_patrols
        if remaining <= 0:
            return 0
        steps_per_round = len(self.path) - 1
        if self.index == steps_per_round:
            return remaining * steps_per_round
        return remaining * steps_per_round - self.index

    def snapshot(self):
        with self.lock:
            return dict(mode=self.mode, grid=self.layout.grid, stations=self.layout.stations,
                        path=self.path, index=self.index, events=list(self.history.recent),
                        error=self.error, paused=self.paused, archive_error=self.archive_error,
                        round_target=self.round_target, target_reached_at=self.target_reached_at,
                        bounds=self.layout.bounds,
                        failures={name: metric["failures"] for name, metric in self.metrics.items()},
                        remaining_steps=self.remaining_steps(),
                        visited=self.arrivals.get(self.index), session=self.session_id, title=self.title,
                        next_station=self.next_station(), threshold=self.threshold,
                        completed_patrols=self.completed_patrols, incidents=self.incidents.snapshot(),
                        injection=self.injection_state())

    def next_station(self):
        for index, station in self.arrivals.items():
            if index > self.index:
                return station
        return self.arrivals[next(index for index in self.arrivals if index > 0)]

    def injection_state(self):
        if not isinstance(self.source, Simulation) or self.layout.anomaly_station is None:
            return None
        return dict(station=self.layout.anomaly_station, enabled=self.source.anomaly_enabled)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("simulation", "bme280"), default="simulation")
    parser.add_argument("--address", type=lambda value: int(value, 0), default=0x76)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", type=Path, default=Path("inspection.csv"))
    parser.add_argument("--layout", type=Path, help="JSON map and ordered stations")
    parser.add_argument("--start-paused", action="store_true")
    parser.add_argument("--rounds", type=int, help="stop and archive after 1–1000 rounds")
    parser.add_argument("--threshold", type=float, default=3.0, help="anomaly score threshold (0–50)")
    parser.add_argument("--interval", type=float, default=0.6, help="seconds per simulation step")
    args = parser.parse_args()
    if args.rounds is not None and not 1 <= args.rounds <= 1000:
        parser.error("--rounds must be between 1 and 1000")
    if not 0 < args.threshold <= 50:
        parser.error("--threshold must be greater than 0 and at most 50")
    if not 0.1 <= args.interval <= 5:
        parser.error("--interval must be between 0.1 and 5 seconds")
    layout = DEFAULT_LAYOUT
    if args.layout is not None:
        try:
            layout = Layout.from_config(json.loads(args.layout.read_text(encoding="utf-8")))
            plan(layout)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    source = Simulation(layout.anomaly_station) if args.mode == "simulation" else BME280(args.address)
    samples = []
    for _ in range(20):
        samples.append(source.read())
        if args.mode == "bme280":
            time.sleep(0.5)
    try:
        mission = Mission(source, args.mode, Baseline.fit(samples), args.log, layout,
                          paused=args.start_paused, threshold=args.threshold)
        mission.set_round_target(mission.session_id, args.rounds)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            if path == "/":
                payload, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
            elif path == "/api/mission":
                self.respond_json(mission.snapshot())
                return
            elif path == "/api/layout":
                self.respond_json(mission.layout_config())
                return
            elif path == "/readings.csv":
                self.respond(csv_snapshot(mission.recent_readings()), "text/csv; charset=utf-8",
                             download="orbit-inspector-readings.csv")
                return
            elif path == "/report.html":
                self.respond(render_report(mission.report()).encode(), "text/html; charset=utf-8",
                             download="orbit-inspector-report.html")
                return
            elif path == "/api/archive":
                self.respond_json(mission.archive.list())
                return
            elif path == "/review":
                self.respond(PAGE.with_name("review.html").read_bytes(), "text/html; charset=utf-8")
                return
            elif path in ("/api/archive/compare", "/api/archive/compare.csv"):
                query = parse_qs(url.query)
                try:
                    first, second = query["first"], query["second"]
                    if len(first) != 1 or len(second) != 1 or first == second:
                        raise ValueError("Choose two different missions")
                    comparison = compare_reports(mission.archive.read(first[0]),
                                                 mission.archive.read(second[0]))
                    if path.endswith(".csv"):
                        self.respond(comparison_csv(comparison), "text/csv; charset=utf-8",
                                     download="orbit-comparison.csv")
                    else:
                        self.respond_json(comparison)
                except FileNotFoundError:
                    self.send_error(404)
                except OSError:
                    self.send_error(500)
                except (ValueError, KeyError, TypeError):
                    self.send_error(400)
                return
            elif path.startswith("/archive/"):
                session, _, extension = path.removeprefix("/archive/").partition(".")
                try:
                    report = mission.archive.read(session)
                    if extension == "json":
                        self.respond_json(report, download=f"orbit-{session}.json")
                        return
                    if extension == "csv":
                        self.respond(trace_csv(report.get("trace", [])), "text/csv; charset=utf-8",
                                     download=f"orbit-{session}-trace.csv")
                        return
                    if extension == "route":
                        self.respond_json(route_review(report))
                        return
                    if extension == "html":
                        self.respond(render_report(report).encode(), "text/html; charset=utf-8",
                                     download=f"orbit-{session}.html")
                        return
                except (OSError, ValueError, TypeError, KeyError):
                    pass
                self.send_error(404)
                return
            elif path == "/api/report":
                self.respond_json(mission.report(), download="orbit-inspector-report.json")
                return
            else:
                self.send_error(404)
                return
            self.respond(payload, kind)

        def do_POST(self):
            if self.path not in ("/api/pause", "/api/resume", "/api/step", "/api/layout",
                                 "/api/acknowledge", "/api/injection", "/api/archive", "/api/title", "/api/round-target", "/api/station-bounds"):
                self.send_error(404)
                return
            # The dashboard sends a custom header that browser forms cannot set.
            if self.headers.get("X-Orbit-Control") != "dashboard":
                self.send_error(403)
                return
            if self.path == "/api/archive":
                try:
                    self.respond_json({"session": mission.save_report(include_empty=True)})
                except OSError:
                    self.respond_json({"error": "Unable to save the report"}, status=500)
                return
            if self.path in ("/api/layout", "/api/acknowledge", "/api/injection", "/api/title", "/api/round-target", "/api/station-bounds"):
                self.handle_json_action()
                return
            if self.path == "/api/step":
                if not mission.step(single=True):
                    self.send_error(409, "Pause the patrol before stepping")
                    return
            elif not mission.set_paused(self.path == "/api/pause"):
                self.respond_json({"error": "更新或清除目标轮数后即可继续。"}, status=409)
                return
            self.respond_json(mission.snapshot())

        def handle_json_action(self):
            if self.headers.get_content_type() != "application/json":
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384:
                    raise ValueError("Request must be between 1 byte and 16 KiB")
                config = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(config, dict):
                    raise ValueError("Expected a JSON object")
                if self.path == "/api/layout":
                    changed = mission.load_layout(Layout.from_config(config))
                    conflict = "Pause the patrol before applying a layout"
                elif self.path == "/api/acknowledge":
                    if not isinstance(config.get("session"), str) or type(config.get("id")) is not int:
                        raise ValueError("Provide the mission session and incident ID")
                    changed = mission.acknowledge(config["session"], config["id"])
                    conflict = "This incident is no longer active"
                elif self.path == "/api/station-bounds":
                    session, station = config.get("session"), config.get("station")
                    if not isinstance(session, str) or not isinstance(station, str):
                        raise ValueError("Provide a mission ID and station")
                    bounds = validate_limits(config.get("bounds"))
                    changed = mission.set_station_bounds(session, station, bounds)
                    conflict = "The active mission has changed"
                elif self.path == "/api/round-target":
                    session = config.get("session")
                    rounds = config.get("rounds", "")
                    if (not isinstance(session, str) or
                            (rounds is not None and (type(rounds) is not int or not 1 <= rounds <= 1000))):
                        raise ValueError("Provide a mission ID and a target of 1–1000 rounds, or null")
                    changed = mission.set_round_target(session, rounds)
                    conflict = "The active mission has changed"
                elif self.path == "/api/title":
                    session = config.get("session")
                    title = config.get("title")
                    if (not isinstance(session, str) or not isinstance(title, str)
                            or len(title.strip()) > 60 or (title.strip() and not title.strip().isprintable())):
                        raise ValueError("Provide a mission ID and a title of at most 60 characters")
                    changed = mission.set_title(session, title.strip())
                    conflict = "The active mission has changed"
                else:
                    if type(config.get("enabled")) is not bool:
                        raise ValueError("Provide enabled as true or false")
                    changed = mission.set_injection(config["enabled"])
                    conflict = "No simulated injection station is configured"
                if not changed:
                    self.respond_json({"error": conflict}, status=409)
                    return
            except OSError:
                self.respond_json({"error": "Unable to archive the current mission"}, status=500)
                return
            except ValueError as error:
                self.respond_json({"error": str(error)}, status=400)
                return
            self.respond_json(mission.snapshot())

        def respond_json(self, value, download=None, status=200):
            payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
            self.respond(payload, "application/json; charset=utf-8", download, status)

        def respond(self, payload, kind, download=None, status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.end_headers()
            self.wfile.write(payload)

    stopped = threading.Event()

    def run_patrol():
        while not stopped.is_set():
            mission.step()
            stopped.wait(args.interval)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        worker = threading.Thread(target=run_patrol)
        worker.start()
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stopped.set()
            worker.join()
            try:
                mission.save_report()
            except OSError as error:
                print(f"Unable to archive mission: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
