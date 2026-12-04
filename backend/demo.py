from datetime import datetime, timedelta, timezone
from math import sin, pi
import json

from . import config

STEP = 15


def demo_power(meter, ts, seconds):
    site = config.SITES[meter["siteId"]]
    local = datetime.fromtimestamp((ts / 1000) - seconds / 2, timezone(timedelta(hours=5, minutes=30)))
    hour = local.hour + local.minute / 60
    daylight = max(0, sin((hour - 6) * pi / 12))
    expected = site["expectedProductionMw"] * 1000 * daylight
    actual = expected * site["currentProductionMw"] / site["expectedProductionMw"]
    return {
        "device_id": meter["id"], "timestamp_ms": ts, "interval_seconds": seconds,
        "powerKw": round(actual, 3), "expectedPowerKw": round(expected, 3),
        "voltage": 640 if daylight > 0 else 0, "current": round(actual / 0.64, 1),
        "panelTempC": round(25 + daylight * 27, 1), "ambientTempC": round(23 + daylight * 10, 1),
        "irradianceWm2": round(daylight * 900),
    }


def seed(store, now):
    end = now // (STEP * 1000) * STEP * 1000
    with store.transaction() as db:
        for meter in config.METERS.values():
            last = db.execute("SELECT MAX(ts) FROM events WHERE device=? AND kind='power'", (meter["id"],)).fetchone()[0]
            if last is not None:
                continue
            # Historical hourly averages, followed by short samples for the live chart.
            split = end - 3600_000
            records = [(ts, 3600) for ts in range(split - 31 * 86400_000, split + 1, 3600_000)]
            records += [(ts, STEP) for ts in range(split + STEP * 1000, end + 1, STEP * 1000)]
            db.executemany("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?)", (
                (f"demo:{meter['id']}:{ts}", meter["id"], "power", ts, now, json.dumps(demo_power(meter, ts, seconds)))
                for ts, seconds in records
            ))


def sample(store, ts):
    for meter in config.METERS.values():
        payload = demo_power(meter, ts, STEP)
        payload["message_id"] = f"demo-{ts}"
        latest = store.latest(meter["id"], "power", ts)
        if latest and latest["ts"] == ts:
            continue
        store.ingest(meter, "power", payload)
