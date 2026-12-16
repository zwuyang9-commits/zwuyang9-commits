"""Regression tests for routing, persistence, the model and the local HTTP API."""
import csv
import io
import json
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from archive import Archive
from demo import make_demo
from history import FIELDS, History, csv_snapshot
from mission import Baseline, Layout, MAP, STATIONS, patrol, plan
from mission_report import render_report
from review import compare_reports, comparison_csv, route_review
from report import summarize
from server import Mission, Simulation


class OrbitTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.csv = Path(temp.name) / "inspection.csv"

    def test_patrol_is_contiguous_and_visits_stations_in_order(self):
        path = patrol()
        stations = {point: name for name, point in STATIONS.items()}
        self.assertEqual([stations[point] for point in path if point in stations],
                         [*STATIONS, "入口"])
        self.assertTrue(all(MAP[y][x] == "." for x, y in path))
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            self.assertEqual(abs(x1-x2) + abs(y1-y2), 1)

    def test_custom_layout_only_samples_scheduled_arrivals(self):
        layout = Layout.from_config({
            "grid": ["....", "####"],
            "stations": [
                {"name": "A", "position": [0, 0]},
                {"name": "C", "position": [3, 0]},
                {"name": "B", "position": [1, 0]},
            ],
            "anomaly_station": "B",
        })
        source = Simulation(layout.anomaly_station)
        baseline = Baseline.fit([source.read() for _ in range(20)])
        mission = Mission(source, "simulation", baseline, self.csv, layout, paused=True)
        self.assertFalse(mission.step())
        for _ in range(len(mission.path)):
            self.assertTrue(mission.step(single=True))
        self.assertTrue(mission.snapshot()["paused"])
        events = mission.snapshot()["events"]
        self.assertEqual([event["station"] for event in events], ["A", "C", "B", "A"])
        self.assertEqual([event["station"] for event in events if event["anomaly"]], ["B"])
        report = mission.report()
        self.assertEqual((report["completed_patrols"], report["samples"], report["alerts"]), (1, 4, 1))
        self.assertEqual(report["stations"]["B"]["alerts"], 1)

    def test_layout_validation_rejects_bad_coordinates_and_disconnected_map(self):
        bad = {"grid": [".#.", ".#."], "stations": [
            {"name": "Left", "position": [0, 0]},
            {"name": "Right", "position": [2, 0]},
        ]}
        with self.assertRaisesRegex(ValueError, "No route"):
            plan(Layout.from_config(bad))
        bad["stations"][1]["position"] = [True, 0]
        with self.assertRaisesRegex(ValueError, "position"):
            Layout.from_config(bad)
        bad["stations"][1]["position"] = [1, 0]
        with self.assertRaisesRegex(ValueError, "not a free cell"):
            Layout.from_config(bad)

    def test_baseline_requires_valid_observations(self):
        with self.assertRaises(ValueError):
            Baseline.fit([(22, 47)])
        with self.assertRaises(ValueError):
            Baseline.fit([(22, 47), (float("nan"), 47)])
        baseline = Baseline.fit([(22, 47), (22, 47)])
        self.assertEqual(baseline.score(22, 47), 0)
        self.assertGreater(baseline.score(29, 63), 3)
        with self.assertRaises(ValueError):
            baseline.score(22, 101)

    def test_custom_threshold_is_applied_and_reported(self):
        class FixedSensor:
            def read(self, station):
                return 23.2, 47
        baseline = Baseline.fit([(22, 47), (22, 47)])
        mission = Mission(FixedSensor(), "simulation", baseline, self.csv, threshold=5)
        mission.step()
        event = mission.snapshot()["events"][0]
        self.assertAlmostEqual(event["score"], 4)
        self.assertFalse(event["anomaly"])
        self.assertEqual(mission.report()["threshold"], 5)

    def test_pause_resume_and_completed_round(self):
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]), self.csv)
        mission.step()
        mission.set_paused(True)
        for _ in range(5):
            mission.step()
        self.assertEqual(mission.snapshot()["index"], 0)
        self.assertEqual(len(mission.snapshot()["events"]), 1)
        mission.set_paused(False)
        for _ in mission.path[1:]:
            mission.step()
        state = mission.snapshot()
        self.assertEqual(state["completed_patrols"], 1)
        self.assertEqual(state["path"][state["index"]], STATIONS["入口"])
        self.assertEqual([event["station"] for event in state["events"] if event["anomaly"]],
                         ["设备区"])
        mission.step()
        self.assertEqual(mission.snapshot()["index"], 1)
        self.assertEqual(len(mission.snapshot()["events"]), 5)

    def test_concurrent_single_steps_write_one_record_per_arrival(self):
        layout = Layout.from_config({
            "grid": ["..", ".."],
            "stations": [{"name": "A", "position": [0, 0]},
                         {"name": "B", "position": [1, 0]}],
        })
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]),
                          self.csv, layout, paused=True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: mission.step(single=True), range(41)))
        self.assertTrue(all(outcomes))
        state = mission.snapshot()
        self.assertEqual(state["completed_patrols"], 20)
        self.assertEqual([row["station"] for row in History(self.csv).recent],
                         ["A", "B"] * 20 + ["A"])
        self.assertEqual(mission.report()["samples"], 41)

    def test_history_recovers_numeric_types_after_interrupted_row(self):
        event = dict(zip(FIELDS, ("2026-01-01T00:00:00+00:00", "入口", 22.0,
                                  47.0, 0.3, False, "simulation")))
        History(self.csv).append(event)
        with self.csv.open("a", encoding="utf-8") as file:
            file.write("2026-01-01,设备")
        history = History(self.csv)
        self.assertEqual(list(history.recent), [event])
        history.append(dict(event, score=4.2, anomaly=True))
        restored = list(History(self.csv, limit=1).recent)
        self.assertEqual(restored, [dict(event, score=4.2, anomaly=True)])
        with self.csv.open() as file:
            self.assertEqual(next(csv.reader(file)), list(FIELDS))

    def test_restore_skips_row_with_partial_unicode_tail(self):
        history = History(self.csv)
        event = dict(zip(FIELDS, ("2026-01-01T00:00:00+00:00", "入口", 22.0,
                                  47.0, 0.3, False, "simulation")))
        history.append(event)
        with self.csv.open("ab") as file:
            file.write(b"incomplete,\xe8")
        recovered = History(self.csv)
        recovered.append(dict(event, score=4.2, anomaly=True))
        self.assertEqual(len(History(self.csv).recent), 2)

    def test_offline_report_keeps_simulation_and_bme280_separate(self):
        history = History(self.csv)
        event = dict(zip(FIELDS, ("2026-01-01T00:00:00+00:00", "入口", 22.0,
                                  47.0, 0.3, False, "simulation")))
        history.append(event)
        history.append(dict(event, temperature=24, score=4.2, anomaly=True))
        history.append(dict(event, mode="bme280", temperature=30))
        report = summarize(self.csv, "simulation")
        self.assertEqual((report["samples"], report["alerts"]), (2, 1))
        self.assertEqual(report["stations"]["入口"]["mean_temperature_c"], 23)
        self.assertEqual(summarize(self.csv, "bme280")["samples"], 1)

    def test_csv_export_types_and_spreadsheet_prefix(self):
        event = dict(zip(FIELDS, ("2026-01-01T00:00:00+00:00", "=A1", 22.0,
                                  47.0, 0.3, False, "simulation")))
        exported = csv_snapshot([event]).decode("utf-8-sig")
        row = next(csv.DictReader(io.StringIO(exported)))
        self.assertEqual(row["station"], "'=A1")
        self.assertEqual(row["temperature"], "22.0")
        self.assertEqual(event["station"], "=A1")

    def test_sensor_error_is_reported_without_invalid_csv_row(self):
        class FailingOnce:
            def read(self, station):
                if station == "入口":
                    return float("inf"), 20
                return 22, 47
        mission = Mission(FailingOnce(), "simulation",
                          Baseline.fit([(22, 47), (22.5, 48)]), self.csv)
        mission.step()
        self.assertIn("Invalid", mission.snapshot()["error"])
        self.assertFalse(self.csv.exists())
        for _ in range(15):
            mission.step()
        self.assertIsNone(mission.snapshot()["error"])
        self.assertEqual(History(self.csv).recent[0]["station"], "设备区")

    def test_incident_is_deduplicated_acknowledged_and_resolved(self):
        layout = Layout.from_config({
            "grid": ["..", ".."],
            "stations": [{"name": "A", "position": [0, 0]},
                         {"name": "B", "position": [1, 0]}],
            "anomaly_station": "B",
        })
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]),
                          self.csv, layout, paused=True)
        for _ in range(4):
            mission.step(single=True)
        active = mission.snapshot()["incidents"]["active"]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["observations"], 2)
        incident_id = active[0]["id"]
        self.assertFalse(mission.acknowledge("stale-session", incident_id))
        self.assertTrue(mission.acknowledge(mission.session_id, incident_id))
        self.assertTrue(mission.snapshot()["incidents"]["active"][0]["acknowledged"])
        self.assertTrue(mission.set_injection(False))
        # A controlled normal reading makes the recovery test independent of random noise.
        source.read = lambda station=None: (22, 47)
        mission.step(single=True)
        mission.step(single=True)
        incidents = mission.report()["incidents"]
        self.assertEqual(incidents["active"], [])
        self.assertEqual(incidents["resolved"], 1)
        self.assertTrue(incidents["recently_resolved"][0]["acknowledged"])

    def test_printable_report_escapes_station_names(self):
        layout = Layout.from_config({
            "grid": ["..", ".."],
            "stations": [{"name": "入口", "position": [0, 0]},
                         {"name": "<b>station</b>", "position": [1, 0]}],
        })
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]), self.csv, layout)
        page = render_report(mission.report())
        self.assertIn("&lt;b&gt;station&lt;/b&gt;", page)
        self.assertNotIn("<b>station</b>", page)
        self.assertIn("没有异常事件", page)

    def test_replay_preserves_partial_journey_and_reading_step(self):
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]),
                          self.csv, paused=True)
        for _ in range(3):
            mission.step(single=True)
        report = mission.report()
        replay = route_review(report)
        self.assertEqual((replay["scope"], replay["last_step"]), ("partial", 2))
        self.assertEqual(replay["trace"][0]["round"], 1)
        self.assertEqual(replay["trace"][0]["step"], 0)
        self.assertEqual(replay["trace"][0]["station"], "入口")
        report.pop("last_step")
        report.pop("trace")
        legacy = route_review(report)
        self.assertEqual(legacy["scope"], "planned")
        self.assertEqual(legacy["last_step"], len(legacy["path"]) - 1)

    def test_replay_records_arrival_at_end_of_correct_round(self):
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]),
                          self.csv, paused=True)
        for _ in range(len(mission.path) + 1):
            mission.step(single=True)
        replay = route_review(mission.report())
        self.assertEqual(replay["completed_patrols"], 1)
        self.assertEqual(replay["latest_step"], 1)
        self.assertEqual(replay["trace"][-1]["step"], len(mission.path) - 1)
        self.assertEqual(replay["trace"][-1]["round"], 1)

    def test_replay_uses_original_path_when_shortest_route_would_change(self):
        layout = {
            "grid": ["..", ".."],
            "stations": [{"name": "A", "position": [0, 0]},
                         {"name": "B", "position": [1, 0]}],
        }
        original = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
        report = {"layout": layout, "completed_patrols": 1,
                  "route": {"path": original, "arrivals": [[0, "A"], [3, "B"], [4, "A"]]}}
        self.assertEqual(route_review(report)["path"], original)
        layout["grid"][1] = "#."
        with self.assertRaisesRegex(ValueError, "blocked"):
            route_review(report)

    def test_compare_matches_stations_and_distinguishes_empty_from_missing(self):
        first = {"stations": {
            "A": {"samples": 4, "alerts": 1, "max_score": 4},
            "B": {"samples": 0, "alerts": 0, "max_score": None},
        }}
        second = {"stations": {
            "A": {"samples": 2, "alerts": 1, "max_score": 5},
            "C": {"samples": 3, "alerts": 0, "max_score": 2},
        }}
        first["layout"] = {"stations": [{"name": "A", "position": [0, 0]}]}
        second["layout"] = {"stations": [{"name": "A", "position": [1, 0]}]}
        a, b, c = compare_reports(first, second)["stations"]
        self.assertEqual(a["delta_percentage_points"], 25)
        self.assertEqual(a["first_position"], [0, 0])
        self.assertEqual(a["second_position"], [1, 0])
        self.assertEqual(b["first"]["samples"], 0)
        self.assertIsNone(b["second"])
        self.assertIsNone(c["delta_percentage_points"])

    def test_comparison_csv_encodes_empty_metrics_and_protects_station_names(self):
        first = {"session": "A", "stations": {"=A1": {"samples": 5, "alerts": 1, "max_score": 4}}}
        second = {"session": "B", "stations": {"=A1": {"samples": 0, "alerts": 0, "max_score": None}}}
        payload = comparison_csv(compare_reports(first, second))
        row = next(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
        self.assertEqual(row["station"], "'=A1")
        self.assertEqual(row["a_alert_rate_pct"], "20.0")
        self.assertEqual(row["b_samples"], "0")
        self.assertEqual(row["change_percentage_points"], "")

    def test_demo_generates_two_distinct_named_missions(self):
        log = make_demo(self.csv.with_suffix(".demo"))
        archive = Archive(log.with_suffix(".csv.missions"))
        calm, hot = archive.list()
        self.assertIn("异常关闭", calm["title"])
        self.assertIn("异常开启", hot["title"])
        self.assertGreater(hot["alerts"], calm["alerts"])
        self.assertTrue(route_review(archive.read(hot["session"]))["trace"])
        with self.assertRaises(FileExistsError):
            make_demo(log.parent)

    def test_archive_survives_restart_and_replaces_saved_snapshot(self):
        source = Simulation()
        baseline = Baseline.fit([source.read() for _ in range(20)])
        first = Mission(source, "simulation", baseline, self.csv, paused=True)
        first.step(single=True)
        session = first.save_report()
        self.assertEqual(first.archive.read(session)["samples"], 1)
        for _ in first.path[1:]:
            first.step(single=True)
        first.load_layout(first.layout)
        restarted = Mission(source, "simulation", baseline, self.csv)
        self.assertEqual(len(restarted.archive.list()), 1)
        self.assertEqual(restarted.archive.list()[0]["completed_patrols"], 1)
        with self.assertRaises(ValueError):
            restarted.archive.read("../other")

    def test_archive_failure_does_not_reset_current_mission(self):
        source = Simulation()
        baseline = Baseline.fit([source.read() for _ in range(20)])
        mission = Mission(source, "simulation", baseline, self.csv, paused=True)
        mission.step(single=True)
        session = mission.session_id
        mission.archive.directory.write_text("can't use a regular file as a directory")
        with self.assertRaises(OSError):
            mission.load_layout(mission.layout)
        self.assertEqual(mission.session_id, session)
        self.assertEqual(mission.report()["samples"], 1)

    def test_round_target_stops_at_home_and_archives_final_reading(self):
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]), self.csv)
        self.assertTrue(mission.set_round_target(mission.session_id, 1))
        self.assertEqual(mission.snapshot()["remaining_steps"], len(mission.path))
        for _ in mission.path:
            self.assertTrue(mission.step())
        state = mission.snapshot()
        self.assertTrue(state["paused"])
        self.assertFalse(mission.step(single=True))
        self.assertFalse(mission.set_paused(False))
        archived = mission.archive.read(state["session"])
        self.assertEqual(archived["round_target"], 1)
        self.assertEqual(archived["trace"][-1]["station"], "入口")
        self.assertEqual(archived["target_reached_at"], state["target_reached_at"])
        with self.assertRaises(ValueError):
            mission.set_round_target(state["session"], 1)
        self.assertFalse(mission.set_round_target("old-run", None))
        self.assertTrue(mission.set_round_target(state["session"], 2))
        self.assertEqual(mission.snapshot()["remaining_steps"], len(mission.path) - 1)
        self.assertTrue(mission.set_paused(False))
        for _ in mission.path[1:]:
            self.assertTrue(mission.step())
        self.assertEqual(mission.archive.read(state["session"])["completed_patrols"], 2)

    def test_failed_target_archive_stays_paused_and_reports_sampling_failures(self):
        class UnavailableSensor:
            def read(self, station):
                raise OSError("sensor offline")

        baseline = Baseline.fit([(22, 47), (22.1, 47.1)])
        mission = Mission(UnavailableSensor(), "bme280", baseline, self.csv)
        mission.archive.directory.write_text("not a directory")
        mission.set_round_target(mission.session_id, 1)
        for _ in mission.path:
            mission.step()
        state = mission.snapshot()
        self.assertTrue(state["paused"])
        self.assertTrue(state["archive_error"])
        self.assertEqual(mission.report()["samples"], 0)
        self.assertEqual(mission.report()["failures"], len(mission.layout.stations) + 1)
        mission.archive.directory.unlink()
        mission.save_report(include_empty=True)
        self.assertIsNone(mission.snapshot()["archive_error"])
        self.assertEqual(mission.archive.read(mission.session_id)["failures"], 5)

    def test_station_bounds_override_normal_baseline_and_archive_reasons(self):
        class StableSensor:
            def read(self, station):
                return 22.0, 47.0

        baseline = Baseline.fit([(22, 47), (22, 47)])
        mission = Mission(StableSensor(), "bme280", baseline, self.csv, paused=True)
        limits = {"temperature_max": 21, "humidity_min": 48}
        self.assertFalse(mission.set_station_bounds("stale", "入口", limits))
        self.assertTrue(mission.set_station_bounds(mission.session_id, "入口", limits))
        mission.step(single=True)
        event = mission.snapshot()["events"][-1]
        self.assertTrue(event["anomaly"])
        self.assertEqual(event["score"], 0)
        self.assertEqual(event["reasons"], ["temperature_above_max", "humidity_below_min"])
        saved = mission.archive.read(mission.save_report())
        self.assertEqual(saved["trace"][-1]["bounds"], limits)
        self.assertEqual(saved["alert_reasons"]["humidity_below_min"], 1)
        self.assertEqual(saved["incidents"]["active"][0]["reasons"], event["reasons"])
        self.assertEqual(Layout.from_config(saved["layout"]).bounds["入口"], limits)
        self.assertIn("温度高于上限", render_report(saved))
        mission.set_station_bounds(mission.session_id, "入口", {})
        self.assertEqual(event["bounds"], limits)
        self.assertEqual(mission.snapshot()["bounds"], {})

    def test_bounds_reject_unknown_station_and_reversed_or_invalid_values(self):
        from limits import validate_limits
        for invalid in ({"temperature_min": 30, "temperature_max": 20},
                        {"humidity_max": 101}, {"humidity_min": True},
                        {"temperature_min": float("nan")}, {"bogus": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_limits(invalid)
        config = {"grid": ["..", ".."], "stations": [
            {"name": "A", "position": [0, 0]}, {"name": "B", "position": [1, 0]},
        ], "bounds": {"Missing": {"temperature_max": 20}}}
        with self.assertRaises(ValueError):
            Layout.from_config(config)

    def test_http_dashboard_and_controls(self):
        script = Path(__file__).with_name("server.py")
        with subprocess.Popen(
            [sys.executable, str(script), "--port", "0", "--log", str(self.csv)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        ) as process:
            try:
                base = process.stdout.readline().strip()
                self.assertTrue(base.startswith("http://127.0.0.1:"))
                with urlopen(base, timeout=3) as response:
                    self.assertIn("温湿度趋势", response.read().decode())
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(base + "/api/pause", method="POST"), timeout=3)
                self.assertEqual(error.exception.code, 403)

                def json_response(path, method="GET", body=None):
                    payload = json.dumps(body).encode() if body is not None else None
                    request = Request(base + path, method=method, data=payload,
                                      headers={"X-Orbit-Control": "dashboard",
                                               "Content-Type": "application/json"})
                    with urlopen(request, timeout=3) as response:
                        return json.load(response)

                paused = json_response("/api/pause", "POST")
                self.assertTrue(paused["paused"])
                time.sleep(0.7)
                self.assertEqual(paused["index"], json_response("/api/mission")["index"])
                stepped = json_response("/api/step", "POST")
                self.assertEqual(stepped["index"], paused["index"] + 1)
                self.assertTrue(stepped["paused"])
                self.assertFalse(json_response("/api/resume", "POST")["paused"])
                with self.assertRaises(HTTPError) as step_error:
                    json_response("/api/step", "POST")
                self.assertEqual(step_error.exception.code, 409)
                with urlopen(base + "/api/report", timeout=3) as response:
                    self.assertIn("attachment", response.headers["Content-Disposition"])
                    self.assertIn("stations", json.load(response))
                time.sleep(0.7)
                self.assertNotEqual(paused["index"], json_response("/api/mission")["index"])

                config = {
                    "grid": ["..#", "..."],
                    "stations": [{"name": "A", "position": [0, 0]},
                                 {"name": "B", "position": [1, 0]}],
                    "anomaly_station": "B",
                }
                with self.assertRaises(HTTPError) as layout_error:
                    json_response("/api/layout", "POST", config)
                self.assertEqual(layout_error.exception.code, 409)
                original = json_response("/api/pause", "POST")
                with self.assertRaises(HTTPError) as invalid_layout:
                    json_response("/api/layout", "POST", {"grid": []})
                self.assertEqual(invalid_layout.exception.code, 400)
                self.assertEqual(json_response("/api/mission")["session"], original["session"])
                state = json_response("/api/layout", "POST", config)
                self.assertNotEqual(state["session"], original["session"])
                self.assertEqual(state["index"], -1)
                self.assertEqual(json_response("/api/layout"), config)
                json_response("/api/step", "POST")
                state = json_response("/api/step", "POST")
                self.assertEqual(state["visited"], "B")
                active = state["incidents"]["active"][0]
                ack = json_response("/api/acknowledge", "POST",
                                    {"session": state["session"], "id": active["id"]})
                self.assertTrue(ack["incidents"]["active"][0]["acknowledged"])
                quiet = json_response("/api/injection", "POST", {"enabled": False})
                self.assertFalse(quiet["injection"]["enabled"])
                with urlopen(base + "/api/report", timeout=3) as response:
                    report = json.load(response)
                self.assertEqual((report["samples"], report["alerts"]), (2, 1))
                self.assertEqual(report["layout"], config)
                named = json_response("/api/title", "POST",
                                      {"session": state["session"], "title": " 样例任务 "})
                self.assertEqual(named["title"], "样例任务")
                self.assertEqual(json_response("/api/archive", "POST")["session"], state["session"])
                self.assertIn(state["session"], [item["session"] for item in json_response("/api/archive")])
                archived = json_response("/archive/" + state["session"] + ".json")
                self.assertEqual(archived["samples"], 2)
                self.assertEqual(archived["title"], "样例任务")
                with urlopen(base + "/readings.csv", timeout=3) as response:
                    self.assertIn("orbit-inspector-readings.csv", response.headers["Content-Disposition"])
                    readings = response.read().decode("utf-8-sig")
                self.assertIn(",B,", readings)
                with urlopen(base + "/report.html", timeout=3) as response:
                    self.assertIn("orbit-inspector-report.html", response.headers["Content-Disposition"])
                    self.assertIn("样例任务", response.read().decode())
                restored = json_response("/api/layout", "POST", archived["layout"])
                self.assertNotEqual(restored["session"], state["session"])
                self.assertTrue(restored["paused"])
                self.assertEqual(json_response("/api/layout"), config)
                self.assertEqual(json_response("/archive/" + state["session"] + ".json")["samples"], 2)
                route = json_response("/archive/" + state["session"] + ".route")
                self.assertEqual(route["trace"][-1]["station"], "B")
                self.assertEqual(route["last_step"], 1)
                with urlopen(base + "/archive/" + state["session"] + ".csv", timeout=3) as response:
                    self.assertIn("-trace.csv", response.headers["Content-Disposition"])
                    trace = list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
                self.assertEqual([row["station"] for row in trace], ["A", "B"])
                self.assertEqual(trace[-1]["step"], "1")
                newer = json_response("/api/archive", "POST")["session"]
                comparison = json_response("/api/archive/compare?first=" + state["session"] + "&second=" + newer)
                self.assertEqual(comparison["first"]["samples"], 2)
                self.assertEqual(comparison["second"]["samples"], 0)
                self.assertEqual(comparison["stations"][1]["name"], "B")
                with urlopen(base + "/api/archive/compare.csv?first=" + state["session"] +
                             "&second=" + newer, timeout=3) as response:
                    self.assertIn("orbit-comparison.csv", response.headers["Content-Disposition"])
                    self.assertIn("change_percentage_points", response.read().decode("utf-8-sig"))
                with urlopen(base + "/review", timeout=3) as response:
                    self.assertIn("路线回放", response.read().decode())
                configured = json_response("/api/station-bounds", "POST",
                    {"session": restored["session"], "station": "A", "bounds": {"temperature_max": 18}})
                self.assertEqual(configured["bounds"]["A"], {"temperature_max": 18})
                target = json_response("/api/round-target", "POST",
                                       {"session": restored["session"], "rounds": 1})
                self.assertEqual(target["round_target"], 1)
                for _ in target["path"]:
                    final = json_response("/api/step", "POST")
                self.assertIsNotNone(final["target_reached_at"])
                self.assertTrue(final["paused"])
                saved = json_response("/archive/" + final["session"] + ".json")
                self.assertEqual(saved["completed_patrols"], 1)
                self.assertEqual(saved["alert_reasons"]["temperature_above_max"], 2)
                with urlopen(base + "/archive/" + final["session"] + ".csv", timeout=3) as response:
                    exported = list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
                self.assertEqual(exported[0]["reasons"], "temperature_above_max")
                with self.assertRaises(HTTPError) as denied:
                    json_response("/api/resume", "POST")
                self.assertEqual(denied.exception.code, 409)
            finally:
                process.terminate()


if __name__ == "__main__":
    unittest.main()
