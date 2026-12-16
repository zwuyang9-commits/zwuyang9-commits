"""Store station readings in append-only CSV and recover recent history."""
import csv
import io
from collections import deque
from math import isfinite

FIELDS = ("time", "station", "temperature", "humidity", "score", "anomaly", "mode")


def iter_readings(file):
    """Yield typed, complete records in their original order."""
    reader = csv.DictReader(file)
    if reader.fieldnames is None:
        return
    if tuple(reader.fieldnames) != FIELDS:
        raise ValueError(f"Unexpected CSV columns in {file.name}")
    for row in reader:
        if None in row or not all(row.values()) or any("\ufffd" in value for value in row.values()):
            continue
        if row["anomaly"] not in ("True", "False") or row["mode"] not in ("simulation", "bme280"):
            continue
        try:
            for field in ("temperature", "humidity", "score"):
                row[field] = float(row[field])
                if not isfinite(row[field]):
                    raise ValueError(field)
        except ValueError:
            continue
        row["anomaly"] = row["anomaly"] == "True"
        yield row



def spreadsheet_text(value):
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_snapshot(records):
    """Export a bounded readout with spreadsheet-safe station names."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for record in records:
        writer.writerow(dict(record, station=spreadsheet_text(record["station"])))
    return output.getvalue().encode("utf-8-sig")


class History:
    def __init__(self, path, limit=200):
        self.path = path
        self.recent = deque(maxlen=limit)
        try:
            file = path.open(newline="", encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return

        with file:
            self.recent.extend(iter_readings(file))

    def append(self, event):
        try:
            with self.path.open("rb") as file:
                file.seek(0, 2)
                empty = file.tell() == 0
                incomplete = False
                if not empty:
                    file.seek(-1, 2)
                    incomplete = file.read(1) != b"\n"
        except FileNotFoundError:
            empty, incomplete = True, False
        with self.path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS, extrasaction="ignore")
            if empty:
                writer.writeheader()
            if incomplete:
                file.write("\r\n")
            writer.writerow(event)
        self.recent.append(event)
