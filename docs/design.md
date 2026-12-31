# Design notes

## Goals
- One computer measures everything, so results are comparable over time.
- Runs unattended for weeks; never disturbs the user; never sends data anywhere except the
  speed-test servers.
- Stdlib-only Python and built-in macOS commands. Ookla's CLI is optional and installed by
  the user (its licence forbids bundling).

## Schedule
**Pings:** once a minute, 3 packets each to the router and to 1.1.1.1 and 8.8.8.8.
Router OK + internet lost = probably beyond the local link (provider, the router's own
connection, VPN or ping filtering); router lost = Wi-Fi/LAN problem. Each round covers about
2 s of the minute, so short drops can be missed. Pinging every 10 s was considered and not
done: six times the wake-ups and rows (about 3 MB a day instead of 0.5 MB, over 1 GB a year)
for charts that are by the minute. A minute is "down"
only when both internet targets lost every packet; its packet loss is the better target's, so
trouble at Cloudflare or Google alone doesn't show as trouble on your line.

**DNS:** each round also asks the Mac's DNS server for `apple.com` with `dig` (built in; it
skips the Mac's cache). A failure while pings work is shown separately and isn't an outage.
**VPN:** if the route to 1.1.1.1 leaves through a tunnel interface (`utun`, `ipsec`, `ppp`),
the minute is labelled; such minutes and tests are left out of the ISP summary. This covers
VPNs that don't become the default route. A split VPN that doesn't carry 1.1.1.1 isn't flagged.

**Speed tests only run while the user is away.** When one is due, the logger waits - as long
as it takes - and checks every 30 s. This keeps tests from slowing the user down, keeps the
user's own traffic out of the results. While the user is at the Mac there are no speed tests;
pings still catch outages.

**Speed tests:** opt-in per network. One every `test_every_hours` (2.5), only on the routers
listed in `speedtest_routers`; with none listed the logger only pings, because a test can move
about 1 GB (up to ~288 GB a month). Nothing guesses which network is "home": the most used one
needn't be. Existing installs with no list also become ping-only: nobody agreed to that data
use, and `install` says so. `test` by hand runs anywhere except an iPhone hotspot.
`speedtests on/off` edits the list; a record is the router MAC plus an optional name and the
date added, which only people read. The logger re-reads the config when it changes. Names go
into the local charts page, not the ISP summary.
The schedule carries on across restarts: the next test is due `test_every_hours` after the
last one stored, or a minute after start if that has passed (e.g. on the first install).
A test fills the line for ~25 s and slows every device on it, so tests are spread out;
2.5 h doesn't divide 24, so test times move through the day. Pings, not speed tests, are
the evidence for outages and instability. The logger never changes the connection.

**Away** = (no keyboard/mouse for `idle_minutes` (5) OR screen locked) AND no app holding a
display-sleep assertion (video calls, video playback) AND the Mac's own traffic is under
5 Mbps over 10 s (a download/upload left running) AND the 1-minute load average is no higher
than the number of cores. Above that, programs queue for the processor and a test measures the
busy Mac rather than the line; the user needn't be typing for that (e.g. a long build). Other devices on the network can't be
seen; `report` flags tests whose pre-test ping was high ("line busy") and leaves them out.

## Data integrity
- A loop tick more than 2 minutes late means the Mac slept: logged as `sleep_gap`, so sleep
  is never mistaken for an outage.
- Every speed test stores the tester, server, and the Wi-Fi link at that moment (band,
  channel, width, signal, noise, tx rate). Ookla tries the configured servers in order, then
  automatic; if Ookla fails, Apple `networkQuality` runs and the reason is recorded.
- No speed tests on mobile data (iPhone hotspot over Wi-Fi or USB).
- After waking from sleep the logger waits 30 s before pinging: the first ping after a wake
  hit 60-100 ms (Wi-Fi still reconnecting) and could even look like an outage.
- Pings never run during a speed test (one loop), so tests don't inflate the ping data.

## Charts page
- A page opened from disk may not read a database or JSON file, but may load a `.js` file next
  to it, and load it again for fresh data. So no server: the logger writes two files next to the
  page and the page reloads them (the refresh button does the same, straight away).
  - `recent.js`, after every ping: the last 7 days, one record per minute, plus tests and sleeps.
    Always 7 days, so writing it costs the same after a year as after a day.
  - `history.js`, every hour: all time, one record per hour, plus tests, sleeps and outages. Old
    hours never change, so hourly is enough; the page builds the newest hours from the minutes.
- The page groups the rest itself: 15 minutes from minutes, days from hours. Totals for minutes
  logged and down; average for packet loss; median for ping, router ping and signal (one spike
  doesn't move "typical"); 95th percentile of the minutes for "slowest 5%" (for days: the median
  of the hours' values); the most common connection. Every step in the period is drawn, so time
  asleep or not logged shows as a gap, never as a line across it.
- Detail levels a period can't have are disabled with the reason: minute and 15 minutes only for
  the last 7 days, hour up to 120 days, day for 3 days or more. Auto picks minute up to 6 hours,
  15 minutes up to 3 days, hour up to 30 days, then day.
- Pings run at the start of each clock minute, so every minute has exactly one set. A fixed
  "60 s after the last one" drifts (each round takes a few seconds) and leaves empty minutes.
- Networks: each record carries its router's MAC (macOS hides Wi-Fi names; router IPs repeat
  across homes). Mesh points of one router share it, so they count as one network. With more
  than one network, each gets a colour (in the order first seen) in a thin row under "Was it
  working?", and the Network switch can show one network only: the others are left out of every
  figure and shown in the strip as "On another network". Nothing is assumed to be "home".
- Demo data (`pingdiary/web/demo.js`, made by `python3 -m pingdiary.demo`): ~11 weeks, simulated
  through a throwaway database and the same export, so it always matches the real format. The
  page shows it when switched to Demo, or when opened with no data next to it (e.g. from the repo).
- One chart library, uPlot (~50 KB, MIT), bundled in `pingdiary/web/vendor` (v1.6.32 from npm,
  checksum verified). No network calls. Text from the data (ISP, server names) is inserted as
  text, never as HTML.
- ISP summary (`#summary/<source>/<from>/<to>/<network>` on the same page, opened in a new tab):
  only facts for the chosen period, printable (light colours, A4).
  - Outages are listed with "router answered", which suggests (not proves) a break beyond the home.
  - Two pattern tables: time of day (3-hour slots) and day of the week. Each shows minutes down,
    packet loss, ping beyond the router (internet minus router: the provider's part, Wi-Fi
    excluded) and typical speed test result.
  - A slot's worst value is bold only if it clearly stands out (≥ 1.25× the typical slot, or
    ≤ 0.9× for speed). Slots with under 3 hours of data are left blank.
- README images (`docs/images`), from demo data only: `dashboard.png` is a headless-Chrome
  screenshot of `pingdiary/web/index.html#demo`; `cli.gif` is a [vhs](https://github.com/charmbracelet/vhs)
  recording with `PINGDIARY_DATA` pointing at a throwaway database filled by `demo.simulate`.

## macOS notes
- **Wi-Fi names are hidden** from scripts without Location Services: `system_profiler` and
  `ipconfig` show `<redacted>`, `networksetup -getairportnetwork` claims "not associated".
  Band, channel, signal, noise and tx rate are readable (`system_profiler`, ~5 s per call).
  So each record stores the router's MAC address (`arp`) and band instead of a name. Both
  bands of one router share the MAC; the band tells them apart. Reading Wi-Fi details can fail
  when the Mac is very busy, so it is retried once before a speed test.
- **Idle:** 5 minutes without input is the default because shorter thresholds fire while
  someone is just reading. While the screen is locked the frontmost app is `loginwindow`.
  Video playback holds a display-sleep assertion (e.g. "Video Wake Lock" in Chrome), which
  blocks a test.
- **Speed tests:** Ookla and `networkQuality` agree within ~10%. A test on a fast fibre
  line moves about 1 GB. An Ookla server can cap results below the line speed, so compare a server
  with others before pinning it in `speedtest_servers`.
- **Background jobs** can't read `~/Desktop` without a permission prompt, so the launchd
  agent runs a copy of the code from the data folder.

## Code
| File | |
|---|---|
| `pingdiary/__main__.py` | the commands |
| `pingdiary/daemon.py` | the logger loop: pings and speed tests |
| `pingdiary/connection.py` | what are we connected to (Wi-Fi details, Ethernet, hotspot) |
| `pingdiary/speedtest.py` | Ookla, falling back to Apple `networkQuality` |
| `pingdiary/networks.py` | the list of networks to speed-test |
| `pingdiary/idle.py` | is the user away? |
| `pingdiary/store.py` | SQLite tables |
| `pingdiary/config.py` | settings and defaults (`PINGDIARY_HOME`, `PINGDIARY_DATA` override the folders) |
| `pingdiary/launchagent.py` | install/uninstall the background job (runs a copy of the code: macOS blocks background jobs from ~/Desktop and ~/Documents) |
| `pingdiary/dashboard.py` | writes the charts page's data files |
| `pingdiary/web/` | the charts page (one HTML file), demo data, the bundled uPlot library |
| `pingdiary/demo.py` | makes the demo data (`python3 -m pingdiary.demo`) |

## Left out on purpose
- Switching Wi-Fi automatically (e.g. to compare 2.4 and 5 GHz): it needs the network
  passwords, drops the connection on every switch, and disrupts other devices. To compare
  bands, join the other one by hand for a few days; every record notes the band.
- A Docker-based tracker (e.g. Speedtest Tracker): needs a VM running all the time, and can't
  tell which interface or Wi-Fi band a test used.
