# Changelog

## 0.3.0 (not released yet)

- `speedtests on [name]`, `speedtests off [name]` and `speedtests` to choose and list the
  networks that get speed tests. No restart needed: the logger picks up config changes.
- The charts page shows your network names.

## 0.2.0 (2027-01-01)

**Changed: speed tests are now opt-in.** Scheduled tests run only on networks listed in
`speedtest_routers`. An empty or missing list used to mean "any network"; it now means ping
only. To keep testing, run `python3 -m pingdiary check`, add your router's address to the
list, and run `install` again. A test can use about 1 GB (up to about 288 GB a month).

- A DNS lookup every minute, to show "connected, but no sites load".
- Minutes through a VPN are labelled and left out of the summary for your ISP.
- An hour split between networks is no longer counted as one of them, and outages don't run
  from one network into the next.
- The ISP summary presents evidence rather than proof, compares public IPs only within a
  network, and names the speed tester used and whether tests were run by hand.
- The docs say that drops shorter than a minute can be missed.
