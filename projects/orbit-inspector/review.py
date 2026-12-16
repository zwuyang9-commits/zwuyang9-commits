"""Reconstruct legacy routes and compare archived station metrics."""
import csv
import io
import json

from history import spreadsheet_text
from mission import Layout, plan


def archived_route(layout, route):
    """Use the archived path so later planner changes cannot alter a replay."""
    if route is None:
        return plan(layout)
    path = route["path"]
    arrivals = dict(route["arrivals"])
    width, height = len(layout.grid[0]), len(layout.grid)
    maximum = 1 + len(layout.stations) * (width * height - 1)
    if not 2 <= len(path) <= maximum:
        raise ValueError("Invalid archived route length")
    for x, y in path:
        if (type(x) is not int or type(y) is not int or not (0 <= x < width and 0 <= y < height)
                or layout.grid[y][x] != "."):
            raise ValueError("Archived path crosses a blocked cell")
    for (x1, y1), (x2, y2) in zip(path, path[1:]):
        if abs(x2 - x1) + abs(y2 - y1) != 1:
            raise ValueError("Archived path contains a discontinuity")
    order = list(layout.stations)
    if list(arrivals.values()) != order + order[:1] or sorted(arrivals) != list(arrivals):
        raise ValueError("Invalid archived station order")
    if min(arrivals) != 0 or max(arrivals) != len(path) - 1:
        raise ValueError("Archived path must begin and end at the entry")
    if any(tuple(path[step]) != layout.stations[name] for step, name in arrivals.items()):
        raise ValueError("Archived arrivals do not match station coordinates")
    return path, arrivals


def route_review(report):
    layout = Layout.from_config(report.get("layout"))
    path, arrivals = archived_route(layout, report.get("route"))
    completed = report["completed_patrols"]
    end = len(path) - 1
    step = report.get("last_step", end)
    if type(step) is not int or not -1 <= step <= end:
        raise ValueError("Invalid archived route progress")
    if completed:
        last_step = end
        scope = "completed"
    elif "last_step" in report:
        last_step = step
        scope = "partial"
    else:
        last_step = end
        scope = "planned"
    return dict(grid=layout.grid, stations=layout.stations, path=path,
                arrivals=arrivals, last_step=last_step, scope=scope,
                latest_step=step, completed_patrols=completed, trace=report.get("trace", []),
                title=report.get("title", ""))



def station_summary(metrics):
    if metrics is None:
        return None
    samples = metrics["samples"]
    return dict(samples=samples, alerts=metrics["alerts"], max_score=metrics["max_score"],
                failures=metrics.get("failures"),
                alert_rate=metrics["alerts"] / samples if samples else None)


def compare_reports(first, second):
    fields = ("session", "title", "started_at", "mode", "completed_patrols", "samples", "alerts", "threshold")
    left, right = first["stations"], second["stations"]
    def positions(report):
        return {entry["name"]: entry["position"]
                for entry in (report.get("layout") or {}).get("stations", [])}

    first_positions, second_positions = positions(first), positions(second)
    stations = []
    for name in dict.fromkeys([*left, *right]):
        a, b = station_summary(left.get(name)), station_summary(right.get(name))
        delta = None
        if a and b and a["alert_rate"] is not None and b["alert_rate"] is not None:
            delta = (b["alert_rate"] - a["alert_rate"]) * 100
        old_point, new_point = first_positions.get(name), second_positions.get(name)
        stations.append(dict(name=name, first=a, second=b, delta_percentage_points=delta,
                             first_position=old_point, second_position=new_point))
    return dict(first={key: first.get(key) for key in fields},
                second={key: second.get(key) for key in fields}, stations=stations)

def comparison_csv(comparison):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("mission_a", "mission_b", "station", "a_samples", "a_alerts",
                     "a_alert_rate_pct", "a_peak_score", "b_samples", "b_alerts",
                     "b_alert_rate_pct", "b_peak_score", "change_percentage_points",
                     "a_x", "a_y", "b_x", "b_y", "a_failed_samples", "b_failed_samples"))

    def columns(metrics):
        if metrics is None:
            return "", "", "", ""
        rate = metrics["alert_rate"]
        return (metrics["samples"], metrics["alerts"],
                "" if rate is None else round(rate * 100, 4), metrics["max_score"])

    for row in comparison["stations"]:
        delta = row["delta_percentage_points"]
        writer.writerow((comparison["first"]["session"], comparison["second"]["session"],
                         spreadsheet_text(row["name"]), *columns(row["first"]),
                         *columns(row["second"]), "" if delta is None else round(delta, 4),
                         *(row["first_position"] or ("", "")), *(row["second_position"] or ("", "")),
                         *((row[key] or {}).get("failures") for key in ("first", "second"))))
    return output.getvalue().encode("utf-8-sig")


def trace_csv(trace):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    fields = ("round", "step", "time", "station", "temperature", "humidity", "score", "anomaly", "mode")
    writer.writerow((*fields, "reasons", "bounds"))
    for event in trace:
        writer.writerow([spreadsheet_text(event[field]) if field == "station" else event[field]
                         for field in fields] + ["|".join(event.get("reasons", [])),
                                                 json.dumps(event.get("bounds", {}), sort_keys=True)])
    return output.getvalue().encode("utf-8-sig")
