"""Group abnormal station readings into incidents that an operator can acknowledge."""
from collections import deque


class Incidents:
    def __init__(self, retained=24):
        self.open = {}
        self.closed = deque(maxlen=retained)
        self.total = 0
        self.resolved = 0

    def observe(self, event):
        station = event["station"]
        incident = self.open.get(station)
        if not event["anomaly"]:
            if incident is not None:
                incident["resolved_at"] = event["time"]
                self.closed.append(self.open.pop(station))
                self.resolved += 1
            return
        if incident is None:
            self.total += 1
            incident = dict(id=self.total, station=station, opened_at=event["time"],
                            observations=0, peak_score=0, acknowledged=False,
                            last_seen=event["time"], resolved_at=None, reasons=[])
            self.open[station] = incident
        incident["observations"] += 1
        incident["reasons"] = list(dict.fromkeys([*incident["reasons"], *event.get("reasons", [])]))
        incident["peak_score"] = max(incident["peak_score"], event["score"])
        incident["last_seen"] = event["time"]

    def acknowledge(self, incident_id):
        for incident in self.open.values():
            if incident["id"] == incident_id:
                incident["acknowledged"] = True
                return True
        return False

    def snapshot(self):
        return {
            "total": self.total,
            "resolved": self.resolved,
            "active": [item.copy() for item in self.open.values()],
            "recently_resolved": [item.copy() for item in reversed(self.closed)],
        }
