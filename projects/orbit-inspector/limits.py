"""Validate per-station environmental bounds and explain triggered limits."""
from math import isfinite

FIELDS = ("temperature_min", "temperature_max", "humidity_min", "humidity_max")

REASON_LABELS = {
    "baseline": "偏离基线",
    "temperature_below_min": "温度低于下限",
    "temperature_above_max": "温度高于上限",
    "humidity_below_min": "湿度低于下限",
    "humidity_above_max": "湿度高于上限",
}


def validate_limits(value):
    if not isinstance(value, dict) or value.keys() - set(FIELDS):
        raise ValueError("Invalid station bounds")
    bounds = {}
    for field, number in value.items():
        low, high = (0, 100) if field.startswith("humidity") else (-100, 200)
        if type(number) not in (int, float) or not low <= number <= high or not isfinite(number):
            raise ValueError(f"{field} must be between {low} and {high}")
        bounds[field] = number
    for metric in ("temperature", "humidity"):
        minimum = bounds.get(metric + "_min")
        maximum = bounds.get(metric + "_max")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(f"{metric} minimum cannot exceed maximum")
    return bounds


def triggered_limits(bounds, temperature, humidity):
    reasons = []
    for metric, value in (("temperature", temperature), ("humidity", humidity)):
        minimum = bounds.get(metric + "_min")
        maximum = bounds.get(metric + "_max")
        if minimum is not None and value < minimum:
            reasons.append(metric + "_below_min")
        if maximum is not None and value > maximum:
            reasons.append(metric + "_above_max")
    return reasons
