# Decisions

Why the project works the way it does: the choices that could have gone another way, what was measured before
making them, and what turned out to be wrong. For the rules as they are now, see [methodology](methodology.md);
for columns, see the [data dictionary](data-dictionary.md). Figures here are from the dates shown and aren't
updated. Dates are 2026.

## Collecting

### Positions every 20 seconds, trip updates every 5 minutes (Nov 25)
Once a minute looked like enough until 580 vehicles were polled six times in a minute: they report every 10–11
seconds, so one report in six was being kept, and most of the stop-time error came from filling the gaps. Over
the first week, 22.6% of on-time verdicts sat within 45 seconds of a cut-off. Trip updates are about 18 times
larger and change slowly: of 276 cancellations on Nov 24, only 6 showed up in a single snapshot. Fetching them
every minute projected to about 13 GB a month, over the 10 GB limit, before compression into daily archives.

**Result:** the median error fell from 17.2 s (Saturday, Nov 21) to 6.3 s (Saturday, Nov 28) in the leave-one-out
check, and from 46.5 s to 19.0 s for 90% of estimates.

**What went wrong:** for the first half day, the :20 snapshot was identical to the :00 one in all 180 pairs
checked. Cloudflare starts the job about 28 seconds after the minute, so both were fetched together. Fetches now
keep their 20-second spacing from whenever the job starts.

### Free tiers with a hard stop (Nov 17)
R2 has no spending cap, so the collector watches its own usage and pauses before the free limit. Raw snapshots
are kept for 60 days and processed tables for good. Site data is built into each deploy, so visitors never cost
a storage read.

### Downloads ship with the site (Nov 29)
Serving files from R2 would let anyone's downloads use up the free read limit, so they are part of each site build.
Stop times are about 3.4 MB a day, so only the last 30 days are offered; the rest would add about 1.2 GB a year to
every deploy. Vehicle numbers are left out: they come straight from the feed, and would let anyone follow one
vehicle, and possibly its driver, all day.

### The collector starts the nightly job, at 8 AM Eastern (Nov 18 and 20)
GitHub's own schedule ran between 75 minutes and 15 hours late, so the Worker starts the job and the schedule is
only a backup. The backup is a separate workflow because GitHub disables scheduled ones in public repositories
after 60 days without activity; it also fails, which emails the owner, when the site is more than two days behind.
A service day isn't over until about 7:15 the next morning. Starting the evening before published
every day about 12 hours late.

### Archive every schedule version (Nov 17)
On Nov 17 the county's "current" schedule was one that started on Nov 23. Only 231 of the 1,679 trip IDs seen
live that day were in it; all 1,679 were in the previous version, which was no longer offered. Matching against
whatever is downloadable would have made nearly every trip look missing.

## What counts

### A route is in or out as a whole (Nov 25)
The feed has no list of its routes, so a route that never appears could be untracked or not running. A first,
hand-kept list missed 12 city routes, most of them new in a schedule change, which raised the published unobserved rate from
11.4% to 15.0% on Nov 23 and from 9.6% to 13.2% on Nov 24. Swiftly's route list settles half of it: no unlisted
route was ever seen that week, but 9 listed routes never reported. Counting only the trips that do report was
rejected, because it adds a route's successes and none of its misses.

### Route 500 is not tracked (Nov 30)
Swiftly lists the Cutler Bay Local, but its own buses don't seem to report. Over Nov 18–29, 14 of its 99 trips were
observed, and those were seen for a median 10% of their minutes (at most 23%), where every other bus route's median
is at least 97%. They came from 13 vehicles, and for 13 of the 14 trips the bus was labeled with another route the same
day. On the three days checked (Nov 24, 28 and 29), no vehicle drove its loop, whatever its label. Counting it would
report missed service the feed can't show. The feed also can't show that it ran, so it's left out, on every published
date, and joins by the same rule as any other route.

### Remove a route's trips on days it publicly doesn't run (Nov 27)
On Thanksgiving the schedule listed 230 Coral Gables Trolley trips that the city doesn't run. Left in, they moved
the day's unobserved rate from 12.3% to 16.0%. Removals need a public source, so "it looked wrong" isn't enough.

The same rule covers part of a day. On Dec 19–20 the county's notice said Metromover service would begin at 2 PM, so
trips scheduled to start before then are removed. On Dec 17–18 Metromover's unobserved rate also rose (39% and 53%),
but no notice was found for those days, so they stay counted.

### A trip shown as canceled that ran is a normal trip (Nov 25)
On Nov 24, 143 of 147 trips the feed had marked canceled ran. All 143 had been shown canceled for exactly 5.5
hours and restored 2–14 hours before their start, which looked like one batch edit (it happens most nights; see
the next entry). Trips that ran are left out of the cancellation rate.

### A cancellation taken back before the start doesn't count (Dec 22)
On most weeknights the feed shows a large batch of trips as canceled and clears it around 6 AM, long before most of
them start. From Tuesday to Friday, 98% of the previous weekday's new cancellations (1,861 of 1,895) come back this
way under the new date; they make up about half of the batch, and the rest is unexplained. Counting any trip ever
marked canceled made two things wrong. Trips that were restored and then never showed up counted as canceled instead
of unobserved: 40 of the 306 canceled trips on three days checked (Dec 3, 15 and 20). And riders seemed to get more
warning than they did, because notice was counted from the overnight batch.

**Result:** those 40 trips are now unobserved, which raises the unobserved rate by 0.4 points on Dec 3, 0.2 on Dec 15
and nothing on Dec 20. Canceled trips with an hour or more of warning went from 151 to 80 over the three days. Trips
"shown canceled" that ran went from 383 to 43. A trip that just disappears from the feed after being canceled stays
canceled, because nothing says it was restored.

## On time

### Buses only (Nov 18)
Metrorail and Metromover delays barely changed within a trip (median spread 59 s) but ranged up to 32 minutes
between trips: 53% of rail trips were over 5 minutes "late" from end to end. That means the feed's trip labels
don't follow the timetable, not that the trains were late.

### Departures, never the first stop, and only timepoints (Nov 18)
The first version gave 47.9% on time with 26.5% early. Trips "leaving early" from the first stop were back on
schedule by the next timepoint (median 24 s off), so those were buses repositioning. Others arrived early and
waited, so departures are judged. Stops between timepoints were rejected: their times are filled in and the
county doesn't hold buses to them.

### One minute early to five minutes late (Nov 20)
No current county document states its definition. The choice matters: on Nov 18 the same departures were 51.5%
on time under this window, 39.0% with no early allowance and 55.4% with 5:59 late. Judging arrivals instead gave
47.1%. The common convention was kept, and comparisons with county figures are ruled out.

### The last stop (Nov 27, corrected Nov 29)
Only 7% of last-stop arrivals were measured on Nov 25, because the feed usually moves a bus to its next trip just
before it gets there. Seven routes have no other stop that can be judged. Following the bus past the relabel fixed
that, and early arrival at the last stop became on time, since riders are getting off.

**What went wrong:** the first version counted buses waiting in the terminal as late. On Nov 28, 11% of its
recovered arrivals took over 2 minutes to cover the last 150 m, typically parked about 60 m short, against 1.7%
of arrivals from the trip's own reports. It also accepted recoveries that began up to 33 km away. The check used
to validate it, the bus's own "stopped at" report, exists only once the bus is at the stop, so it couldn't show
either problem. Arrival now means within 150 m, and recoveries must begin within 500 m. Bus on time that day was
53.3% before any of this, 55.2% with the first version and 56.6% now. The early rule raises it: without it, the
first version gave 50.9%.

**Checked since (Nov 29):** routes 601 and 602 stayed low (28.3% and 36.1% over Nov 18–28). A test of their trip
labels found the buses really do run slower than scheduled; see the
[accuracy report](accuracy-report.md#two-routes-that-stay-low-601-and-602).

### Follow the real run, not the first report (Dec 22)
A bus is often labeled with its trip while it's still driving to the first stop. If that drive touches the route
partway along, the bus seems to start there, and every report from the real run then looked like it was going
backward and was dropped. One route 35 trip on Dec 15 had 3 of its 86 stops timed. From Nov 18 to Dec 21, 2,555
observed bus trips were seen for over half their minutes but had under 10% of their stops timed. The pipeline now
looks for the run that gets farthest along the route.

**Result:** on three days checked (Dec 3, 15 and 20), 2.2% to 2.6% more stop checks and 1.9% to 3.9% more bus
headways, with one existing check lost. Bus on time moved by 0.03 to 0.16 points, and more on the routes hit
hardest. Stops judged over 30 minutes early, a sign of a wrong track, fell from 47 to 15. The accuracy
checks didn't change, and couldn't have shown the problem: they only test the reports that were kept.

## Headways

### Low-coverage days don't count in rankings (Nov 27)
The Metromover inner loop showed 74.6% "long gaps" over 7 days. It's scheduled every 2.5 minutes, but only part
of its trips were in the feed, so the cars that did report looked about 6 minutes apart every day. Those days were
already flagged; the ranking added them in anyway.

## Trusting the numbers

### No field observations (Nov 17)
Nobody rides along with a stopwatch, so accuracy is measured against the vehicles' own reports and never called
independent. Two errors in that check were found by following up its worst cases. It first counted time spent
sitting at a stop as estimation error (a maximum of 7,052 s on Nov 18; 575 s once fixed, Nov 20). It then trusted
"stopped at" labels that contradicted the GPS: route 602 buses claimed to be at their last stop while 18 km away
(Nov 25).

### Only GitHub's runner publishes (Nov 25)
Republishing the first week from a Windows laptop passed every check, yet two days each had one bus stop
classified differently. Floating-point results differ in the last digit between platforms, and a rare stop time
sits exactly on a boundary. Library versions and the runner are pinned, each day's record lists them, and
publishing from anywhere else is refused.
