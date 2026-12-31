# pingdiary

**Is your internet actually bad, or does it just feel that way?** pingdiary quietly
measures your connection from your Mac, minute by minute, for weeks. It shows you when the
internet dropped, how fast it really is, and whether the problem is your Wi-Fi or your ISP.

![The charts page, with demo data](docs/images/dashboard.png)

- **Outages:** pings your router and the internet once a minute, so you see when the internet
  was down and for roughly how long. A drop shorter than a minute can be missed.
- **Wi-Fi or ISP?** If the router answers but the internet doesn't, the trouble is probably
  beyond your Wi-Fi: your provider, the router's own connection, a VPN or ping filtering.
- **"Connected, but no sites load":** looks a name up (DNS) once a minute too.
- **Real speeds (opt-in):** on the networks you choose, runs a speed test every few hours
  while you're away from the Mac. It uses a lot of data: see below.
- **Evidence for your ISP:** a short report for any dates you pick, ready to save as PDF.
  It covers outages, speeds, and problems that repeat at the same times of day or days of the
  week.
- **Before and after:** compare a new router, plan, Wi-Fi band or Ethernet. Every record
  notes what the Mac was connected to.

It's private and simple:
- Everything stays on your Mac.
- It's plain Python with nothing to install.
- The charts page opens straight from disk.

## Try it

See the page with made-up data first: the
[demo page](https://aaronteoh.github.io/pingdiary/), or an
[example report for an ISP](https://aaronteoh.github.io/pingdiary/#summary/demo/1782907200/1785499200/02:00:5e:00:00:01).
You can also open `pingdiary/web/index.html` from this folder in your browser.

To measure your own connection, you need:
- a Mac
- its built-in `python3`. The first time you run it, macOS may offer to install the "Command
  Line Tools"; say yes.

There's nothing else to install: no `pip`, no virtual environment.

```bash
curl -fsSL https://github.com/aaronteoh/pingdiary/archive/refs/tags/v0.2.0.tar.gz | tar xz && cd pingdiary-0.2.0
python3 -m pingdiary check       # what am I connected to? is everything set up?
python3 -m pingdiary install     # start logging (pings only) in the background, from login on
python3 -m pingdiary dashboard   # open the charts page (bookmark it: it updates every minute)
```

For speed tests, Ookla's `speedtest` is recommended, as ISPs accept it more widely. Without
it, macOS's built-in `networkQuality` is used. Installing it needs
[Homebrew](https://brew.sh). Accept Ookla's licence yourself by running it once:

```bash
brew tap teamookla/speedtest && brew install speedtest && speedtest
```

![The commands, with demo data](docs/images/cli.gif)

## Speed tests on your networks

The logger pings on every network. It runs scheduled speed tests only on the networks you
choose, as many as you like. (The `speedtests` commands are not in the 0.2.0 download
yet; to use them now, get the code with `git clone`.) Connect the Mac to a network, then:

```bash
python3 -m pingdiary speedtests on home      # the name is optional, and shows on the charts
python3 -m pingdiary speedtests              # list your networks
python3 -m pingdiary speedtests off          # stop testing this one (or: off home)
```

No restart is needed. A test still waits until it's due and you're away from the Mac.
`on` never changes a network that's already listed; to rename one, edit
`~/.config/pingdiary/config.json`. A hand-written list looks like this (only `id`, the
router address that `check` shows, is required):

```json
{
  "speedtest_routers": [{"id": "02:00:5e:00:00:01", "name": "home"}]
}
```

## Commands

| `python3 -m pingdiary …` | |
|---|---|
| `check` | what you're connected to, and whether everything is set up |
| `install` / `uninstall` | start / stop the background logger (your data is kept) |
| `dashboard` | open the charts page |
| `report [DAYS]` | a text summary of the last DAYS days (default 7) |
| `speedtests` | the networks that get speed tests: `on [name]`, `off [name]` |
| `test` | one speed test now |
| `run` | run the logger in this window instead (Ctrl-C to stop) |

After updating the code, run `install` again.

**To stop:** run `python3 -m pingdiary uninstall`. Logging stops and doesn't start again at
login; your data is kept. **To remove everything:** run `uninstall`, then delete
`~/Library/Application Support/pingdiary` and `~/.config/pingdiary`.

**For your ISP:** on the charts page, pick the dates, then click **Summary for your ISP**. It
opens the report in a new tab; print it or save it as PDF. Pick a long period, such as 90 days,
to show a problem keeps coming back.

## Good to know

- **The Mac has to be awake** to measure. Sleep shows as sleep, never as an outage. For
  round-the-clock data, keep it plugged in and stop it sleeping (System Settings →
  Battery/Energy).
- **What counts as "away":**
  - no keyboard or mouse for 5 minutes, or the screen is locked
  - no video or call keeping the screen awake
  - the Mac itself isn't using more than 5 Mbps
  - the Mac isn't overloaded: no more programs waiting for the processor than it has cores
    (the 1-minute load average from `uptime`)
- **Speed tests:**
  - **Off until you choose a network**, with `python3 -m pingdiary speedtests on`.
  - **Data use:** each test fills your line for about 25 s and can use about 1 GB on fast
    fibre. Every 2.5 h, that is up to about 288 GB a month.
  - **Upgrading from an earlier version:** an empty or missing `speedtest_routers` used to
    mean "any network". It now means ping only; run `speedtests on` there to keep testing.
  - They never run on an iPhone hotspot.
- **Optional settings** live in `~/.config/pingdiary/config.json`; copy
  `config.example.json` to start:
  - `test_every_hours` (default 2.5)
  - `speedtest_servers`: Ookla server ids in order of preference, listed by `speedtest -L`.
    An automatic pick can be a server that caps your speed.
  - `speedtest_routers`: the networks to run scheduled speed tests on, as the router
    addresses that `check` shows. Empty (the default) means ping only.
- **VPNs:** minutes measured through a VPN are labelled, no scheduled speed test runs, and
  the summary for your ISP leaves them out.
- **What's logged:** pings, a DNS lookup of `apple.com` and speed tests are tagged with the connection type, band, channel,
  signal and the router's hardware (MAC) address. Speed tests also record your public IP and
  ISP. Wi-Fi names and location aren't logged, because macOS hides them from scripts.
- **Several networks** (home, office, a café) show up by router address, each in its own
  colour. Pick one on the page to see only its figures. `check` tells you which address is the
  network you're on.
- **Your data is in** `~/Library/Application Support/pingdiary/`: `pingdiary.sqlite` is
  plain SQLite, and the charts page lives in `dashboard/`. It never goes into this repo
  folder, and `.gitignore` blocks data files if you copy them here by mistake.
- **Requirements:** macOS with the built-in `python3` (3.9 or later).

## If something's wrong

1. **Start with `python3 -m pingdiary check`.** It shows the connection, the speed tester and
   whether the logger is running.
2. **The page says "is the logger running?"** Run `install` again. Then look at the end of the
   log for the error:

   ```bash
   tail -20 ~/Library/Application\ Support/pingdiary/daemon.log
   ```
3. **No speed tests?**
   - Scheduled tests run only on networks in `speedtest_routers`, and wait until you're away.
   - If the Mac sleeps whenever you leave it, they rarely get a chance.
   - `python3 -m pingdiary test` runs one now.
   - Skipped tests show in `report` under "Events".
4. **Ookla errors:** run `speedtest` once yourself and accept the licence.
5. **Big gaps in the charts:** the Mac was asleep (grey in "Was it working?").

How it works, and notes on macOS: [docs/design.md](docs/design.md).

## Licence

MIT. Bundles [uPlot](https://github.com/leeoniya/uPlot) (MIT) for the charts.
