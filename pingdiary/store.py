"""SQLite storage. One file in DATA_DIR (outside the repo). Times are Unix seconds (UTC).

Tables:
  pings      - one row per target per minute (router, 1.1.1.1, 8.8.8.8, and a DNS lookup)
  speedtests - one row per speed test, with the Wi-Fi link details at that moment
  events     - start/stop, sleep gaps, skipped tests, errors
"""
import json
import sqlite3
import time

from pingdiary import config

DB_PATH = config.DATA_DIR / "pingdiary.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS pings (
  ts REAL NOT NULL, kind TEXT, iface TEXT, band TEXT, channel INTEGER, rssi_dbm INTEGER, router_mac TEXT,
  target TEXT, target_role TEXT, sent INTEGER, received INTEGER,
  rtt_min_ms REAL, rtt_avg_ms REAL, rtt_max_ms REAL, vpn INTEGER
);
CREATE INDEX IF NOT EXISTS pings_ts ON pings(ts);
CREATE TABLE IF NOT EXISTS speedtests (
  ts REAL NOT NULL, kind TEXT, iface TEXT, slot_role TEXT, router_mac TEXT,
  band TEXT, channel INTEGER, width TEXT, rssi_dbm INTEGER, noise_dbm INTEGER, tx_rate_mbps REAL,
  tester TEXT, server_id INTEGER, server_name TEXT, isp TEXT, public_ip TEXT,
  down_mbps REAL, up_mbps REAL, ping_ms REAL, jitter_ms REAL,
  loaded_ping_down_ms REAL, loaded_ping_up_ms REAL, packet_loss REAL,
  bytes_total INTEGER, duration_s REAL, result_url TEXT, error TEXT, fallback_reason TEXT, raw TEXT, vpn INTEGER
);
CREATE INDEX IF NOT EXISTS speedtests_ts ON speedtests(ts);
CREATE TABLE IF NOT EXISTS events (ts REAL NOT NULL, type TEXT NOT NULL, detail TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
"""


class Store:
    def __init__(self, path=DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        for table in ("pings", "speedtests"):  # databases from before `vpn` was recorded
            if "vpn" not in [r[1] for r in self.db.execute(f"PRAGMA table_info({table})")]:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN vpn INTEGER")

    def _insert(self, table, row):
        cols = ", ".join(row)
        self.db.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        self.db.commit()

    def event(self, type_, detail=None, ts=None):
        self._insert("events", {"ts": ts or time.time(), "type": type_,
                                "detail": json.dumps(detail, default=str) if detail is not None else None})

    def ping(self, row):
        self._insert("pings", row)

    def speedtest(self, row):
        self._insert("speedtests", row)

    def close(self):
        self.db.close()
