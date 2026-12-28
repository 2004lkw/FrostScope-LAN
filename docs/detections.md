# Detection Library

Open **Tips & Notes → Detection Library**. All 328 checks are visible from the start. A check can match several records and one record can have several tips.

1. Search for a symptom, fix or ID such as `cert.soon`. Filter by family, state, priority or category.
2. Select a title to see the trigger, evidence needed, next steps and default setting. Use **View open tips** or **View reviewed** to see the exact matches.
3. Use the switch to save one change immediately for the entire dashboard. Bulk actions ask for confirmation and include all filtered rows, even those below **Show more**. **Restore defaults** resets the whole library to 90 enabled and 238 off.
4. Choose **Export CSV** for the definitions, switches and counts that match your filters. Clear filters first for the complete catalog. The file omits addresses, names, observations and admin notes.

![An expanded certificate check in the Detection Library with sample data](images/detection-library.png)

## Read the result

| State | Meaning |
| --- | --- |
| Open | At least one matching record needs review. |
| Reviewed | All current matches have been reviewed. You can reopen a tip individually. |
| No matches | The check had eligible records and none matched. |
| Waiting for data | No suitable observations are available yet. Open the check to see what it needs. |
| Off | This check creates no tips. Its prior reviews and your notes are kept. |

The counters above the filters count checks across the entire library. Each check shows how many eligible records it evaluated. The **Tips** and **Reviewed** tabs count individual findings. Turning a check on reuses available observations immediately. These switches control recommendations. The separate scan and add-on settings control data collection.

## What the checks cover

| Area | Checks | Examples |
| --- | ---: | --- |
| Website availability and reliability | 38 | Consecutive misses, recurring outages, response-time changes |
| HTTP responses and redirects | 71 | Individual status codes, redirect cycles, unexpected destinations |
| Delivery and caching | 56 | Inconsistent lengths, cache directives, retry delays |
| Certificate dates and screenshots | 18 | Renewal windows, expired certificates, failed captures |
| Page usability | 36 | Missing labels, repeated IDs, zoom restrictions |
| Services | 20 | Confirmed closures, recovery, intermittent replies |
| Device identity and reachability | 14 | Duplicate names, cached reverse names, independent signs of availability |
| [Pi-hole Sync](pi-hole-sync.md) | 35 | Missing values on responding servers, alias loops, conflicting destinations |
| [UniFi Insights](unifi-insights.md) | 16 | Live address conflicts, Wi-Fi signal and concurrent latency |
| Workspace health | 24 | Scan failures, scheduling, update checks and integration health |

### How FrostScope uses evidence

- Website and service tips use monitored records. Time comparisons use the last 64 completed runs, up to 20 observations per website and 10 per service. A website destination change resets the timing baseline. A latency regression requires three recent successful timings against seven earlier ones, at least a threefold increase and a rise of at least 500 ms.
- New website observations come from existing responses after upgrade. The detection table stores diagnostic flags, counts and certificate validity dates. It does not store cookies, bodies, raw headers or certificates. Date checks alone cannot establish certificate trust or confirm the identity of a server.
- Page usability is opt-in. These hints use complete static HTML samples within the existing 32 KiB limit. Check the rendered page before making changes, especially on sites that construct controls with JavaScript.
- A silent ping or unanswered SNMP check cannot establish that a device is down. Pi-hole comparisons ignore unreachable servers and held records. UniFi identity and Wi-Fi checks require fresh controller observations. Turning either add-on off leaves its definitions visible and stops its findings.
- Checks describe observed behavior. FrostScope does not infer a software vulnerability from a port, device vendor or page title. Check the current product documentation and deployed version before planning maintenance.

**Copy brief** previews a manual handoff. The record name or address starts unchecked. Review anything you include before sharing it. Copying the brief sends nothing to an external service and grants no access. See [Tips & Notes](guide.md#tri-action) for private notes and individual reviews.
