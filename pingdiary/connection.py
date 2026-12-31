"""What is this Mac connected to right now? Read-only.

macOS 14+ hides the Wi-Fi name (SSID) and location from scripts without Location Services.
What is readable, and logged: connection type, band, channel, signal, and the router's
hardware (MAC) address - which tells one router (home, office, cafe) from another.
"""
import json
import re
import subprocess
import time


IPHONE_HOTSPOT_GATEWAY = "172.20.10.1"  # iPhone Personal Hotspot always uses 172.20.10.0/28
# Connections that use mobile data: never run speed tests on these (pings are fine).
METERED_KINDS = {"iphone_hotspot", "iphone_usb"}


DATA_NOTE = "one test can use about 1 GB on fast fibre; every 2.5 h that is up to about 288 GB a month"


def speedtest_allowed(snap):
    # "hotspot" also covers a VPN running over an iPhone hotspot, where the kind is "other"
    return (snap["kind"] not in METERED_KINDS and snap["kind"] != "offline"
            and not (snap.get("wifi") or {}).get("hotspot"))


def run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def hardware_ports():
    """{'en0': 'Wi-Fi', 'en7': 'USB 10/100/1000 LAN', ...}"""
    _, out, _ = run(["networksetup", "-listallhardwareports"])
    ports, name = {}, None
    for line in out.splitlines():
        if line.startswith("Hardware Port:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("Device:") and name:
            ports[line.split(":", 1)[1].strip()] = name
            name = None
    return ports


def wifi_device(ports=None):
    ports = ports or hardware_ports()
    return next((dev for dev, name in ports.items() if name == "Wi-Fi"), None)


def ipv4(dev):
    _, out, _ = run(["ifconfig", dev])
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m and not m.group(1).startswith("169.254.") else None


def default_route():
    _, out, _ = run(["route", "-n", "get", "default"])
    dev = re.search(r"interface: (\S+)", out)
    gw = re.search(r"gateway: (\S+)", out)
    return (dev.group(1) if dev else None), (gw.group(1) if gw else None)


VPN_INTERFACES = ("utun", "ipsec", "ppp", "tun", "tap")


def on_vpn():
    """Do pings to the internet leave through a tunnel? Asks for the route to one of the ping
    targets: some VPNs take the traffic without becoming the default route."""
    _, out, _ = run(["route", "-n", "get", "1.1.1.1"])
    m = re.search(r"interface: (\S+)", out)
    return bool(m) and m.group(1).startswith(VPN_INTERFACES)


def router_of(dev):
    """Router IP for one interface, even when another interface has the default route."""
    code, out, _ = run(["ipconfig", "getoption", dev, "router"])
    return out if code == 0 and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", out) else None


def mac_of(ip):
    if not ip:
        return None
    run(["ping", "-c", "1", "-t", "1", ip], timeout=3)  # make sure the ARP entry is fresh
    _, out, _ = run(["arp", "-n", ip])
    m = re.search(r" at ([0-9a-f:]{11,17}) ", out)
    return m.group(1) if m else None


def wifi_details():
    """SSID (if macOS shows it), band, channel, width, signal, noise, tx rate. Takes ~5 s."""
    code, out, _ = run(["system_profiler", "SPAirPortDataType", "-json"], timeout=60)
    if code != 0:
        return None
    try:
        for iface in json.loads(out)["SPAirPortDataType"][0]["spairport_airport_interfaces"]:
            cur = iface.get("spairport_current_network_information")
            if not cur:
                continue
            ch = str(cur.get("spairport_network_channel") or "")
            bw = re.search(r"^(\d+)\s*\(([\d.]+GHz),\s*(\d+MHz)\)", ch)
            sn = re.search(r"(-?\d+) dBm / (-?\d+) dBm", str(cur.get("spairport_signal_noise") or ""))
            ssid = cur.get("_name")
            return {
                "ssid": None if ssid in (None, "<redacted>") else ssid,
                "ssid_hidden_by_macos": ssid == "<redacted>",
                "band": bw.group(2) if bw else None,
                "channel": int(bw.group(1)) if bw else None,
                "width": bw.group(3) if bw else None,
                "rssi_dbm": int(sn.group(1)) if sn else None,
                "noise_dbm": int(sn.group(2)) if sn else None,
                "tx_rate_mbps": cur.get("spairport_network_rate"),
                "phy_mode": cur.get("spairport_network_phymode"),
                "security": cur.get("spairport_security_mode"),
            }
    except (KeyError, IndexError, ValueError):
        pass
    return None


def snapshot(with_wifi_details=True):
    """Everything about the current connection, as one dict."""
    ports = hardware_ports()
    wdev = wifi_device(ports)
    route_dev, route_gw = default_route()

    if route_dev is None:
        kind = "offline"
    elif route_dev == wdev:
        kind = "iphone_hotspot" if route_gw == IPHONE_HOTSPOT_GATEWAY else "wifi"
    elif "iPhone" in ports.get(route_dev, ""):
        kind = "iphone_usb"
    elif route_dev in ports:
        kind = "ethernet"
    else:
        kind = "other"  # VPN tunnel (utun), etc.

    snap = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind,
            "default_interface": route_dev, "default_port": ports.get(route_dev),
            "default_gateway": route_gw, "ipv4": ipv4(route_dev) if route_dev else None,
            "router_mac": mac_of(route_gw) if route_gw else None, "wifi_device": wdev, "wifi": None,
            "vpn": on_vpn()}

    if wdev and ipv4(wdev):  # Wi-Fi is joined (it may or may not carry the default route)
        w = wifi_details() if with_wifi_details else {}
        w = w or {}
        w["gateway"] = router_of(wdev)
        w["gateway_mac"] = mac_of(w["gateway"])
        w["hotspot"] = w["gateway"] == IPHONE_HOTSPOT_GATEWAY
        snap["wifi"] = w
    return snap

