"""Writes pingdiary/web/demo.js: simulated measurements for the charts page's "Demo" switch.

    python3 -m pingdiary.demo

All made up: about 11 weeks of a home connection on 5 GHz Wi-Fi (a week on 2.4 GHz in the
middle), slower evenings, a few outages and one spell of
failed name lookups, the Mac asleep most nights, one afternoon a week at a cafe on a VPN. The provider is "Example
ISP" and the addresses are from the documentation range 203.0.113.0/24. It goes through a
throwaway database and the same export as real data, so the demo always matches the format.
Times are UTC: the page shows them in the viewer's time zone.
"""
import json
import math
import random
import tempfile
from pathlib import Path

from pingdiary import dashboard
from pingdiary.store import Store

END = 1785499200  # 31 Jul 2026, 12:00 UTC - fixed, so the file only changes when the code does
DAYS = 75
OUT = Path(__file__).resolve().parent / "web" / "demo.js"


def simulate(db, rnd):
    start = END - DAYS * 86400
    local = lambda ts: (ts % 86400) / 3600  # demo clock: UTC
    midnight0 = start - start % 86400
    # when the Mac sleeps: most nights, and a nap now and then
    sleeps = []
    for d in range(DAYS + 1):
        m = midnight0 + d * 86400
        sleeps.append((m + int((1 + (d % 3) * 0.5) * 3600), m + int(7.5 * 3600)))
        if rnd.random() < 0.4:
            nap = m + rnd.randint(10, 17) * 3600
            sleeps.append((nap, nap + rnd.randint(20, 90) * 60))
    sleeps = [s for s in sleeps if start < s[1] <= END]
    events = [(b, "sleep_gap", {"from": a, "to": b, "minutes": round((b - a) / 60, 1)}) for a, b in sleeps]
    outages = {start + d * 86400 + h * 3600: n for d, h, n in [(9, 12, 4), (23, 19, 12), (41, 13, 37), (58, 3, 6), (70, 11, 3)]}
    ips = ["203.0.113.24", "203.0.113.87", "203.0.113.140"]
    pings, tests = [], []
    down_until, next_test, t = 0, start + 600, start
    while t < END:
        if any(a <= t < b for a, b in sleeps):
            t += 60
            continue
        day, hod = (t - start) // 86400, local(t)
        on24 = 30 <= day < 37  # a week on 2.4 GHz
        cafe = day % 7 == 3 and 14 <= hod < 17  # a second network (another router)
        for o, n in outages.items():
            if o <= t < o + 60:
                down_until = t + n * 60
        busy = 19 <= hod < 23  # evening: everyone streaming
        kind, band = "wifi", "2GHz" if on24 else "5GHz"
        rssi = round((-55 if on24 else -72 if cafe else -63) + rnd.gauss(0, 2.5))
        router = max(1.0, rnd.gauss(6 if on24 or cafe else 3, 1.5 if on24 or cafe else 0.7))
        inet = router + max(1.0, rnd.gauss(14 if cafe else 4, 1)) + (rnd.uniform(6, 22) * math.sin(math.pi * (hod - 19) / 4) if busy else 0)
        if rnd.random() < 0.004:
            inet += rnd.uniform(40, 160)  # a spike
        lost = 1 if rnd.random() < (0.012 if busy else 0.003) else 0
        vpn = int(cafe)  # the cafe afternoons go through a VPN
        dns_ok = not (day == 66 and hod >= 20 and hod < 20.3) and not t < down_until
        pings.append((t + 2, kind, band, 36 if not on24 else 6, rssi, "02:00:5e:00:00:02" if cafe else "02:00:5e:00:00:01",
                      "dns", "dns", 1, int(dns_ok), None, 12.0 if dns_ok else None, None, vpn))
        for target, role in [("192.0.2.1", "router"), ("1.1.1.1", "internet"), ("8.8.8.8", "internet")]:
            down = t < down_until and role == "internet"
            recv = 0 if down else 3 - (lost if role == "internet" else 0)
            rtt = None if recv == 0 else round((router if role == "router" else inet) * rnd.uniform(0.9, 1.1), 2)
            mac = "02:00:5e:00:00:02" if cafe else "02:00:5e:00:00:01"
            pings.append((t + rnd.uniform(0, 3), kind, band, 36 if not on24 else 6, rssi, mac, target, role, 3, recv, rtt, rtt, rtt, vpn))
        if (t >= next_test and not busy or t >= next_test + 4 * 3600) and not cafe:  # tests wait while you're at the Mac
            slow = 0.75 if busy else 1
            down_mbps = rnd.gauss(70, 10) if on24 else rnd.gauss(470, 35) * slow
            up_mbps = rnd.gauss(55, 8) if on24 else rnd.gauss(430, 30) * slow
            ping = round(inet, 1)
            lag = rnd.gauss(620, 120) if on24 else rnd.gauss(52, 12)
            tests.append({"ts": t + 30, "kind": kind, "iface": "en0", "slot_role": "scheduled", "router_mac": "02:00:5e:00:00:01", "band": band,
                          "channel": 6 if on24 else 36, "width": "20MHz" if on24 else "80MHz", "rssi_dbm": rssi,
                          "noise_dbm": -94, "tx_rate_mbps": 144 if on24 else rnd.choice([866, 1200]), "tester": "ookla",
                          "server_name": "Example ISP - Example City", "isp": "Example ISP",
                          "public_ip": ips[0 if day < 26 else 1 if day < 52 else 2],
                          "down_mbps": round(down_mbps, 1), "up_mbps": round(up_mbps, 1), "ping_ms": ping,
                          "jitter_ms": round(rnd.uniform(0.3, 2), 2), "loaded_ping_down_ms": round(ping + lag, 1),
                          "loaded_ping_up_ms": round(ping + lag * 0.6, 1), "packet_loss": 0,
                          "bytes_total": int((down_mbps + up_mbps) * 1e6 / 8 * 12), "duration_s": 25})
            next_test = t + 2.5 * 3600
        t += 60
    cols = "ts, kind, band, channel, rssi_dbm, router_mac, target, target_role, sent, received, rtt_min_ms, rtt_avg_ms, rtt_max_ms, vpn"
    db.db.executemany(f"INSERT INTO pings ({cols}) VALUES ({', '.join('?' * 14)})", pings)
    for row in tests:
        db.db.execute(f"INSERT INTO speedtests ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
    db.db.executemany("INSERT INTO events (ts, type, detail) VALUES (?, ?, ?)",
                      [(ts, typ, json.dumps(d)) for ts, typ, d in events])
    db.db.commit()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "demo.sqlite"
        db = Store(path)
        simulate(db, random.Random(1))
        db.close()
        data = {"recent": dashboard.build_recent(path, END, {"02:00:5e:00:00:01": "Home", "02:00:5e:00:00:02": "Cafe"}), "history": dashboard.build_history(path, END)}
    OUT.write_text("// Simulated data for the Demo switch - written by: python3 -m pingdiary.demo\n"
                   f"window.PINGDIARY_DEMO={json.dumps(data, separators=(',', ':'))};\n")
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
