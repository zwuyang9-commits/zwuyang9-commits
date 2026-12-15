"""Run a local inspection dashboard and record each station visit."""
import argparse
import csv
import json
import random
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mission import Baseline, MAP, STATIONS, patrol

PAGE = Path(__file__).with_name("dashboard.html")


class Simulation:
    def __init__(self):
        self.random = random.Random(42)

    def read(self, station=None):
        hot = station == "设备区"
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
    def __init__(self, source, mode, baseline, log):
        self.source = source
        self.mode = mode
        self.baseline = baseline
        self.log = log
        self.lock = threading.Lock()
        self.path = patrol()
        self.stations = {point: name for name, point in STATIONS.items()}
        self.index = -1
        self.events = []
        self.error = None

    def step(self):
        with self.lock:
            self.index = (self.index + 1) % len(self.path)
            position = self.path[self.index]
            station = self.stations.get(position)
            if station is None:
                return
            try:
                temperature, humidity = self.source.read(station)
                score = self.baseline.score(temperature, humidity)
                event = {
                    "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "station": station, "temperature": round(temperature, 2),
                    "humidity": round(humidity, 2), "score": round(score, 2),
                    "anomaly": score >= 3, "mode": self.mode,
                }
                with self.log.open("a+", newline="", encoding="utf-8") as file:
                    writer = csv.DictWriter(file, fieldnames=list(event))
                    if file.tell() == 0:
                        writer.writeheader()
                    writer.writerow(event)
                self.events = (self.events + [event])[-20:]
                self.error = None
            except (OSError, RuntimeError) as error:
                self.error = str(error)

    def snapshot(self):
        with self.lock:
            return dict(mode=self.mode, grid=MAP, stations=STATIONS,
                        path=self.path, index=self.index, events=self.events,
                        error=self.error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("simulation", "bme280"), default="simulation")
    parser.add_argument("--address", type=lambda value: int(value, 0), default=0x76)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", type=Path, default=Path("inspection.csv"))
    args = parser.parse_args()
    source = Simulation() if args.mode == "simulation" else BME280(args.address)
    samples = []
    for _ in range(20):
        samples.append(source.read())
        if args.mode == "bme280":
            time.sleep(0.5)
    mission = Mission(source, args.mode, Baseline.fit(samples), args.log)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                payload, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
            elif self.path == "/api/mission":
                payload = json.dumps(mission.snapshot(), ensure_ascii=False).encode()
                kind = "application/json; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

    stopped = threading.Event()

    def run_patrol():
        while not stopped.is_set():
            mission.step()
            stopped.wait(0.6)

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


if __name__ == "__main__":
    main()
