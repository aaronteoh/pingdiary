"""Speed tests: Ookla `speedtest` when installed (preferred), Apple `networkQuality` otherwise.

Every result has the same keys and says which tester produced it. Ookla tries the
configured server ids in order, then lets Ookla pick. The Ookla licence must have been
accepted once by the user (run `speedtest` in Terminal); this module never accepts it.
"""
import json
import shutil
import time

from pingdiary.connection import run

OOKLA_PATHS = ["speedtest", "/opt/homebrew/bin/speedtest", "/usr/local/bin/speedtest"]
FIELDS = ["tester", "server_id", "server_name", "isp", "public_ip", "down_mbps", "up_mbps", "ping_ms", "jitter_ms",
          "loaded_ping_down_ms", "loaded_ping_up_ms", "packet_loss", "bytes_total", "duration_s",
          "result_url", "error", "fallback_reason", "raw"]


def _blank(tester):
    return dict.fromkeys(FIELDS) | {"tester": tester}


def ookla_path():
    for p in OOKLA_PATHS:
        found = shutil.which(p)
        if found:
            return found
    return None


def ookla(binary, iface, server_id=None):
    res = _blank("ookla")
    cmd = [binary, "-f", "json", "-I", iface] + (["-s", str(server_id)] if server_id else [])
    code, out, err = run(cmd, timeout=180)
    last = (out.splitlines() or [""])[-1]
    try:
        d = json.loads(last)
    except json.JSONDecodeError:
        if "accept" in out.lower() and "license" in out.lower():
            res["error"] = "Ookla licence not accepted: run `speedtest` once in Terminal"
        else:
            res["error"] = f"exit {code}: {(err or out)[:300]}"
        return res
    if d.get("type") != "result":
        res["error"] = (d.get("message") or d.get("error") or str(d))[:300]
        return res
    dl, ul, ping, srv = d["download"], d["upload"], d["ping"], d["server"]
    res.update({
        "server_id": srv.get("id"), "server_name": f"{srv.get('name')} - {srv.get('location')}",
        "isp": d.get("isp"), "public_ip": d.get("interface", {}).get("externalIp"),
        "down_mbps": round(dl["bandwidth"] * 8 / 1e6, 2), "up_mbps": round(ul["bandwidth"] * 8 / 1e6, 2),
        "ping_ms": round(ping["latency"], 2), "jitter_ms": round(ping["jitter"], 2),
        "loaded_ping_down_ms": round(dl.get("latency", {}).get("iqm", 0), 2) or None,
        "loaded_ping_up_ms": round(ul.get("latency", {}).get("iqm", 0), 2) or None,
        "packet_loss": d.get("packetLoss"),
        "bytes_total": dl.get("bytes", 0) + ul.get("bytes", 0),
        "duration_s": round((dl.get("elapsed", 0) + ul.get("elapsed", 0)) / 1000, 1),
        "result_url": d.get("result", {}).get("url"), "raw": last,
    })
    return res


def network_quality(iface):
    res = _blank("networkQuality")
    t0 = time.time()
    code, out, err = run(["networkQuality", "-I", iface, "-s", "-c", "-M", "60"], timeout=180)
    try:
        d = json.loads(out)
    except json.JSONDecodeError:
        res["error"] = f"exit {code}: {(err or out)[:300]}"
        return res
    if "dl_throughput" not in d:
        res["error"] = str(d.get("error_description") or d)[:300]
        return res

    def rpm_to_ms(rpm):  # responsiveness is round-trips per minute under load
        return round(60000 / rpm, 2) if rpm else None

    res.update({
        "server_name": d.get("test_endpoint"),
        "down_mbps": round(d["dl_throughput"] / 1e6, 2), "up_mbps": round(d.get("ul_throughput", 0) / 1e6, 2),
        "ping_ms": round(d["base_rtt"], 2) if d.get("base_rtt") else None,
        "loaded_ping_down_ms": rpm_to_ms(d.get("dl_responsiveness")),
        "loaded_ping_up_ms": rpm_to_ms(d.get("ul_responsiveness")),
        "bytes_total": (d.get("dl_bytes_transferred") or 0) + (d.get("ul_bytes_transferred") or 0),
        "duration_s": round(time.time() - t0, 1), "raw": out,
    })
    return res


def measure(iface, server_ids):
    """Best available result for one interface. Never raises."""
    binary = ookla_path()
    errors = []
    if binary:
        for sid in list(server_ids) + [None]:  # None = let Ookla choose
            res = ookla(binary, iface, sid)
            if not res["error"]:
                return res
            errors.append(f"ookla {sid or 'auto'}: {res['error']}")
            if "licence" in res["error"]:
                break
    res = network_quality(iface)
    if binary:  # Ookla is installed but every attempt failed: say why we fell back
        res["fallback_reason"] = "; ".join(errors)[:1000]
    return res
