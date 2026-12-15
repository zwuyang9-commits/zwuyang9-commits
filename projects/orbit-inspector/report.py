"""Summarize an inspection CSV without launching the dashboard."""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from history import iter_readings


@dataclass
class StationSummary:
    samples: int = 0
    alerts: int = 0
    temperature_total: float = 0
    humidity_total: float = 0
    max_score: float = 0
    latest_reading: str = ""

    def update(self, record):
        self.samples += 1
        self.alerts += record["anomaly"]
        self.temperature_total += record["temperature"]
        self.humidity_total += record["humidity"]
        self.max_score = max(self.max_score, record["score"])
        self.latest_reading = record["time"]

    def to_dict(self):
        return {
            "samples": self.samples, "alerts": self.alerts,
            "mean_temperature_c": round(self.temperature_total / self.samples, 2),
            "mean_relative_humidity_pct": round(self.humidity_total / self.samples, 2),
            "max_score": self.max_score, "latest_reading": self.latest_reading,
        }


def summarize(path, mode):
    groups = {}
    with path.open(newline="", encoding="utf-8", errors="replace") as file:
        for record in iter_readings(file):
            if record["mode"] == mode:
                name = record["station"]
                if name not in groups:
                    groups[name] = StationSummary()
                groups[name].update(record)
    return {
        "mode": mode,
        "samples": sum(station.samples for station in groups.values()),
        "alerts": sum(station.alerts for station in groups.values()),
        "stations": {name: station.to_dict() for name, station in groups.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--mode", required=True, choices=("simulation", "bme280"))
    args = parser.parse_args()
    try:
        report = summarize(args.csv, args.mode)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Report error: {error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
