"""Plan inspection routes and learn an environmental baseline."""
from collections import deque
from dataclasses import dataclass
from math import hypot
from statistics import mean, stdev

MAP = (
    "..........",
    "..###.....",
    "......#...",
    ".##...#...",
    "......#...",
    "..........",
)
STATIONS = {"入口": (0, 0), "设备区": (8, 1), "储藏区": (9, 5), "工作区": (2, 5)}


def route(start, goal):
    parents = {start: None}
    pending = deque([start])
    while pending:
        point = pending.popleft()
        if point == goal:
            path = []
            while point is not None:
                path.append(point)
                point = parents[point]
            return path[::-1]
        x, y = point
        for neighbor in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            nx, ny = neighbor
            if (0 <= ny < len(MAP) and 0 <= nx < len(MAP[ny])
                    and MAP[ny][nx] == "." and neighbor not in parents):
                parents[neighbor] = point
                pending.append(neighbor)
    raise ValueError(f"No route from {start} to {goal}")


def patrol():
    points = list(STATIONS.values())
    path = [points[0]]
    for target in points[1:] + points[:1]:
        path.extend(route(path[-1], target)[1:])
    return path


@dataclass(frozen=True)
class Baseline:
    temperature: float
    humidity: float
    temperature_scale: float
    humidity_scale: float

    @classmethod
    def fit(cls, samples):
        temperatures, humidities = zip(*samples)
        return cls(mean(temperatures), mean(humidities),
                   max(stdev(temperatures), 0.3), max(stdev(humidities), 1.0))

    def score(self, temperature, humidity):
        return hypot(
            (temperature - self.temperature) / self.temperature_scale,
            (humidity - self.humidity) / self.humidity_scale,
        )
