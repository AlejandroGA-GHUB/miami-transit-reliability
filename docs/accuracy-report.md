# Accuracy report

How close the estimated stop times are, and how far that can be trusted. Covers Nov 18–28, 2026, every day
published so far, as published on Nov 29. How the checks work is in [methodology](methodology.md#7-accuracy-of-estimated-stop-times).

**This isn't independent verification.** Both checks compare our estimates with the same vehicles' own GPS
reports. No one timed buses in the street. The checks measure the estimating, not GPS errors or a vehicle
logged into the wrong trip.

## Result

Estimated stop times are typically off by about **6 to 7 seconds**, and 90% are off by under **20 seconds**.
Both checks agree. Saturday, Nov 28 is the first full day with positions every 20 seconds.

| Check on Nov 28 | Comparisons | Typical error (median) | 90% within | Largest | Bias (median) |
|---|---|---|---|---|---|
| Leave one out | 524,899 | 6.3 s | 19.0 s | 337 s | -0.1 s |
| Vehicle says it stopped | 161,942 | 7.4 s | 19.8 s | 882 s | -0.5 s |

Nov 18–26 used a position every minute, and Nov 27 changed over during the day. Positions three times as often cut
the error to about a third. The closest comparison is Saturday to Saturday:

| | Nov 21 (every minute) | Nov 28 (every 20 s) |
|---|---|---|
| Leave one out, median | 17.2 s | 6.3 s |
| Leave one out, 90% within | 46.5 s | 19.0 s |
| Vehicle says it stopped, median | 17.2 s | 7.4 s |
| Vehicle says it stopped, 90% within | 44.2 s | 19.8 s |

## Every day

| Date | Positions | Leave one out: median / 90% / max (s) | Vehicle says it stopped: median / 90% / max (s) |
|---|---|---|---|
| Nov 18 | every minute | 17.1 / 46.9 / 285 | 17.4 / 44.6 / 1,108 |
| Nov 19 | every minute | 17.5 / 47.4 / 295 | 17.6 / 44.8 / 902 |
| Nov 20 | every minute | 18.1 / 47.8 / 300 | 18.0 / 45.1 / 882 |
| Nov 21 | every minute | 17.2 / 46.5 / 298 | 17.2 / 44.2 / 845 |
| Nov 22 | every minute | 17.1 / 46.4 / 299 | 17.2 / 44.3 / 740 |
| Nov 23 | every minute | 18.0 / 48.1 / 299 | 17.9 / 45.0 / 1,577 |
| Nov 24 | every minute | 18.0 / 48.0 / 295 | 17.8 / 44.9 / 1,458 |
| Nov 25 | every minute | 17.0 / 47.6 / 300 | 17.3 / 44.8 / 1,208 |
| Nov 26 | every minute | 16.2 / 47.0 / 286 | 16.6 / 44.2 / 793 |
| Nov 27 | mixed | 6.5 / 20.7 / 351 | 8.2 / 23.9 / 2,543 |
| Nov 28 | every 20 s | 6.3 / 19.0 / 337 | 7.4 / 19.8 / 882 |

## What it means for on time

A small error can only change a verdict when the bus is near a cut-off. On Nov 28, 8.4% of the 21,359 bus stop
checks were within 19 seconds (the 90% figure) of one, so the error could have moved those. On Nov 21, with the
error as it was then, 19.9% of the 19,519 checks were within 45 seconds.

## Two routes that stay low: 601 and 602

Over Nov 18–28, route 601 was on time in 28.3% of 901 stop checks and route 602 in 36.1% of 963, so their
trip labels were tested before trusting this. A wrong label shows as a fixed offset along the whole trip.

| Nov 23–25, 27 and 28 | 601 | 602 | Other routes (3, 11, 27, 77) |
|---|---|---|---|
| Trips measured for run time | 565 | 362 | 468–918 each |
| Run time, middle 80% of the route (median) | 61 min | 71 min | 52–75 min |
| Scheduled for the same stretch (median) | 49 min | 62 min | 56–74 min |
| Run time ÷ scheduled (median) | 1.23 | 1.13 | 0.94–0.99 |
| Same ratio, midnight–6 AM | 0.94 | 0.96 | 0.92–0.99 |
| Delay added from start to end of trip (median) | 12.9 min | 9.5 min | -3.1 to -1.7 min |

- **They run slower than scheduled.** The time between two stops doesn't depend on which trip a bus is labeled
  as. These routes take longer than scheduled in the day and about as long as scheduled after midnight, and the
  delay grows along the trip. Metrorail, whose labels are known not to follow the timetable, doesn't do this
  (1.04 on the same measure).
- **Starting on time doesn't fix it.** Of trips that left near the start of the route within the on-time window
  and had their last stop judged, 37.5% of 491 (601) and 45.1% of 497 (602) ended on time.
- **The trips not judged look the same.** A third of observed trips have no judged last stop. Near the end
  of the route, 72.8% of unjudged and 70.9% of judged 601 trips were over 5 minutes late (602: 62.7% and 62.6%).

So wrong labels aren't the main cause. This doesn't prove every label is right: direction 0 of 601 starts
12 to 18 minutes late on weekdays with a trip every 15 minutes, so some may be one trip off. It also doesn't say why
the buses are slow.

## Known limits

- **Largest errors.** The worst values come from the "vehicle says it stopped" check. The largest on Nov 23 and 24 were
  buses waiting just outside the stop radius, which moves the estimated arrival, not the departure that on time uses.
  Nov 27's (2,543 s) hasn't been looked into.
- **Last stops.** Reached when a bus comes within 150 m, or followed past the feed's relabel to its next trip. The
  checks above can't confirm either.
- **Metrorail and Metromover** are in these figures (both checks cover all modes) but aren't judged on time.
- **Missing data.** Vehicle positions were captured on every scheduled fetch on Nov 28 (5,041 of 5,041), and the
  lowest day had 99.0% (Nov 21).
