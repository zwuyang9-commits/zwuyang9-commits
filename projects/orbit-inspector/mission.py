"""Plan inspection routes and learn an environmental baseline."""
from collections import deque
from dataclasses import dataclass, field
from math import hypot, isfinite
from statistics import mean, stdev

from limits import validate_limits

MAP = (
    "..........",
    "..###.....",
    "......#...",
    ".##...#...",
    "......#...",
    "..........",
)
STATIONS = {"入口": (0, 0), "设备区": (8, 1), "储藏区": (9, 5), "工作区": (2, 5)}


@dataclass(frozen=True)
class Layout:
    grid: tuple
    stations: dict
    anomaly_station: str = None
    bounds: dict = field(default_factory=dict)

    def as_config(self):
        return {
            "grid": list(self.grid),
            "stations": [{"name": name, "position": list(point)}
                         for name, point in self.stations.items()],
            "anomaly_station": self.anomaly_station,
            **({"bounds": self.bounds} if self.bounds else {}),
        }

    @classmethod
    def from_config(cls, config):
        if not isinstance(config, dict):
            raise ValueError("Layout must be a JSON object")
        grid = config.get("grid")
        if (not isinstance(grid, list) or not 2 <= len(grid) <= 30 or
                not all(isinstance(row, str) for row in grid)):
            raise ValueError("Grid must contain 2–30 text rows")
        width = len(grid[0])
        if not 2 <= width <= 30 or any(len(row) != width or set(row) - {".", "#"} for row in grid):
            raise ValueError("Grid must be rectangular and use only '.' and '#'")
        entries = config.get("stations")
        if not isinstance(entries, list) or not 2 <= len(entries) <= 12:
            raise ValueError("Provide 2–12 stations in visit order")
        stations = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Each station must be an object")
            name, point = entry.get("name"), entry.get("position")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24 or not name.isprintable():
                raise ValueError("Station names must contain 1–24 printable characters")
            name = name.strip()
            if not isinstance(point, list) or len(point) != 2 or any(type(n) is not int for n in point):
                raise ValueError(f"{name}: position must be [x, y]")
            x, y = point
            if not (0 <= x < width and 0 <= y < len(grid)) or grid[y][x] != ".":
                raise ValueError(f"{name}: position is not a free cell")
            if name in stations or (x, y) in stations.values():
                raise ValueError(f"{name}: duplicate station name or position")
            stations[name] = (x, y)
        anomaly = config.get("anomaly_station")
        if anomaly is not None and (not isinstance(anomaly, str) or anomaly not in stations):
            raise ValueError("anomaly_station must name a configured station")
        bounds = config.get("bounds", {})
        if not isinstance(bounds, dict) or bounds.keys() - stations.keys():
            raise ValueError("Station bounds must reference configured stations")
        limits = {name: validate_limits(value) for name, value in bounds.items()}
        return cls(tuple(grid), stations, anomaly, limits)


DEFAULT_LAYOUT = Layout(MAP, STATIONS, "设备区")


def route(start, goal, grid=MAP):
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
            if (0 <= ny < len(grid) and 0 <= nx < len(grid[ny])
                    and grid[ny][nx] == "." and neighbor not in parents):
                parents[neighbor] = point
                pending.append(neighbor)
    raise ValueError(f"No route from {start} to {goal}")


def plan(layout=DEFAULT_LAYOUT):
    stops = list(layout.stations.items())
    first_name, first_point = stops[0]
    path = [first_point]
    arrivals = {0: first_name}
    for name, target in stops[1:] + stops[:1]:
        path.extend(route(path[-1], target, layout.grid)[1:])
        arrivals[len(path) - 1] = name
    return path, arrivals


def patrol():
    return plan()[0]


def validate_reading(temperature, humidity):
    if not isfinite(temperature) or not isfinite(humidity) or not 0 <= humidity <= 100:
        raise ValueError("Invalid temperature or relative humidity")
    return temperature, humidity


@dataclass(frozen=True)
class Baseline:
    temperature: float
    humidity: float
    temperature_scale: float
    humidity_scale: float

    @classmethod
    def fit(cls, samples):
        readings = [validate_reading(*sample) for sample in samples]
        if len(readings) < 2:
            raise ValueError("At least two baseline readings are required")
        temperatures, humidities = zip(*readings)
        return cls(mean(temperatures), mean(humidities),
                   max(stdev(temperatures), 0.3), max(stdev(humidities), 1.0))

    def score(self, temperature, humidity):
        validate_reading(temperature, humidity)
        return hypot(
            (temperature - self.temperature) / self.temperature_scale,
            (humidity - self.humidity) / self.humidity_scale,
        )
