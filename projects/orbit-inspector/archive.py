"""Persist mission reports independently of the live dashboard."""
import json
import re
from tempfile import NamedTemporaryFile
from pathlib import Path

SESSION_ID = re.compile(r"[0-9a-f]{12}")


class Archive:
    def __init__(self, directory):
        self.directory = directory

    def path_for(self, session):
        if not SESSION_ID.fullmatch(session):
            raise ValueError("Invalid mission ID")
        return self.directory / (session + ".json")

    def save(self, report):
        target = self.path_for(report["session"])
        self.directory.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                delete=False) as file:
            temporary = Path(file.name)
            try:
                json.dump(report, file, ensure_ascii=False, allow_nan=False)
                file.flush()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)

    def read(self, session):
        return json.loads(self.path_for(session).read_text(encoding="utf-8"))

    def list(self):
        reports = []
        fields = ("session", "started_at", "mode", "completed_patrols", "samples", "alerts")
        for path in self.directory.glob("*.json"):
            if not SESSION_ID.fullmatch(path.stem):
                continue
            try:
                report = self.read(path.stem)
                if report["session"] == path.stem:
                    reports.append(dict({field: report[field] for field in fields},
                                        title=report.get("title", ""),
                                        target_reached_at=report.get("target_reached_at")))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return sorted(reports, key=lambda item: (item["started_at"], item["session"]), reverse=True)
