"""Generate two named simulated missions for trying route review and comparison."""
import argparse
from pathlib import Path

from mission import Baseline
from server import Mission, Simulation


def make_demo(directory):
    directory.mkdir(parents=True, exist_ok=False)
    log = directory / "inspection.csv"
    for title, anomaly in (("车间巡检 · 异常开启", True), ("车间巡检 · 异常关闭", False)):
        source = Simulation()
        mission = Mission(source, "simulation",
                          Baseline.fit([source.read() for _ in range(20)]), log, paused=True)
        mission.set_title(mission.session_id, title)
        mission.set_injection(anomaly)
        for _ in mission.path:
            mission.step(single=True)
        mission.save_report()
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for demo data")
    args = parser.parse_args()
    try:
        log = make_demo(args.directory)
    except FileExistsError:
        parser.error("Choose a directory that does not exist")
    print(f"Generated two mission reports in {log.with_suffix(log.suffix + '.missions')}")
