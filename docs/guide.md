[FrostScope](../README.md) / [Installation](installation.md) / [Maintenance](maintenance.md)

# Using FrostScope

Start with **Settings → Network scope**. Choose the private IPv4 networks you manage and the web ports you want to monitor. Review the example values before you save. FrostScope checks known sites first and runs one scan at a time.

## Choose what to check

| Control | What it does |
| --- | --- |
| **Scan now** | Runs the saved scope once. |
| **Targeted scan** | Checks a subset of your configured addresses and a one-time set of web ports. The schedule stays unchanged. |
| **Exclude** (⊘) | Skips an IP and port while preserving history. Resume it under **All-time seen → Excluded**. |
| **Ping devices** | Checks each included address once. A service run limits pings to the known devices selected for that run. See [ping permission](installation.md#ping-permission) if results show **Unavailable**. |
| **Reverse DNS** | Uses the container’s resolver for responding addresses. A failed lookup keeps the last good name marked as cached. |

Addresses accept comma-separated private IPv4 addresses, inclusive ranges and CIDRs. Ports accept individual values and ranges. A job can include up to 4,096 IPs, 256 ports and 135,000 combinations. Raw print ports 9100–9102 are reserved. An in-progress request can finish after you exclude an address.

For a one-time check, enter a subset such as `192.168.50.20-192.168.50.22` and `443,8080-8082`. A site found on a one-time port remains in history. Add that port to the saved scope for regular checks.

## Schedule

Open **Settings → Schedule**. Disable **Automatic scans** for manual operation, or choose one of two schedules.

- **Interval** accepts hours, minutes and seconds, from one second to 30 days. A full scan restarts the interval. A scheduled run waits for an active scan to finish.
- **Days & time** runs every 1–365 days at a local time. Review the time zone. The first run uses the next occurrence, then counts calendar days. Manual runs leave the date intact. A missed run catches up once. A daylight-saving gap moves the time forward, and a repeated time runs only once.

## Websites and all-time history

Under **Full network**, choose **Websites** for web responses or **Services** for port checks. Services appears when enabled in Settings.

In Websites, select **Add name** or an existing name to edit it in place. Save with the checkmark or Enter. Escape cancels. The detected title stays visible. Use **Named** and **Needs a name** to filter the list. The information button opens the timeline, notes, [preview](installation.md#website-screenshots) and individual check. Site links open in new tabs. The back arrow returns to the view where you opened the website, including your position on the Network map.

**Online** means the site sent a web response, including a redirect, error or sign-in challenge. Use **Pages & sign-ins** to narrow the list. A failed check marks a site **Missed**. Two consecutive misses mark it **Offline** by default. **All-time seen** retains offline and excluded sites. Checks of other sites do not count as misses.

FrostScope follows up to five permitted redirects on the same IP, including HTTPS on an allowed port. Details and exports retain the original response and address. If a redirect changes hosts, downgrades HTTPS, enters a loop or includes an excluded port, sensitive path or query, the original link remains available. Some sites require a specific hostname or client certificate.

## Full network and Network map

For more room on a tablet, tap the expand icon beside **30-day history**. It hides the navigation and summary panels while keeping the filters, history and export controls. Tap the contract icon or press Escape to restore the previous layout. Changing pages also ends focus.

The panel icon at the top left hides or shows the sidebar across the dashboard. The browser remembers your choice on that device. On narrow screens, use the **Menu** button to open a temporary drawer.

**Full network** groups results by IP. Select a subnet or all networks, then search for a name, IP, service or port. Choose **All records** to include untested entries or **DNS without response** to review named addresses with no current positive check. Select an IP for details.

In **Custom name**, select **Add name** or the current device name. Save an empty field to clear it. The name follows the IP, even if DHCP later assigns that IP to another device. Website labels appear underneath and remain independent. You can also edit the device name in the map details or UniFi Insights. Saved scans are read-only.

On tablets, device details wrap into labeled rows. With UniFi Insights enabled, the MAC address, registered vendor, copy button, signal and band stay together for each client. Search by vendor or select an IP to see its [IEEE prefix](unifi-insights.md#mac-vendors).

**Network map** uses the CIDRs in **Settings → Network scope**. Enter a larger boundary under **Inventory networks** to group existing records, enabled UniFi clients and saved Pi-hole names. This field accepts IPv4 prefixes from /0 through /32. It never adds active checks. Unmasked ranges use /24 pages where no boundary is specified.

A /16 opens as 256 blocks. Select a block to see individual addresses, then choose **Full network** to view or export those records. Select an empty address in a live inventory network to name or favorite it. Dashed squares have no record. Only consecutive addresses with confirmed negative results count toward the longest gap.

Save nested networks separately to select them from the subnet menu. **All networks** counts each address once. The active scope keeps its separate 4,096-address limit.

Toggle **Web**, **Services**, **Ping** and **DNS** to compare results. Split colors mark multiple response types within a block or address. A violet outline indicates a DNS name. New snapshots remember the boundaries in effect when saved.

Reverse lookups have a five-second budget per scan. Deferred addresses get priority later. For separate DNS servers on different subnets, configure the resolver to route the reverse zones. Names appear separately from custom labels and never count as a response.

[Pi-hole Sync](pi-hole-sync.md) can supply saved names and aliases. [UniFi Insights](unifi-insights.md) adds client details, MAC addresses and Wi-Fi readings. Both integrations are optional.

### Import a device list

Save your network boundaries first. Go to **Settings → Data → Import CSV → Device inventory** and select a UTF-8 CSV with an **IP address** column and an optional **Device name** column. Each file can contain up to 65,536 rows within 5 MB. Excluded or out-of-scope rows stop the whole import.

Imported names appear alongside custom names. Importing again fills missing names and preserves existing ones. Imported records never trigger checks or count as replies. **Remove imported list** clears only that list. Saved history keeps its original view.

### Favorites

Star a website or device to pin it to **Home**. Device stars follow the IP, so check the name after a DHCP lease changes. A device can be a favorite even if it only has a DNS record. Its websites have their own stars. Drag favorite tiles to reorder them. Turn off **Personal homepage** to hide Home.

### 30-day history

In either network view, choose **30-day history**, select a date and pick a completed scan. Switch views or export the snapshot, then choose **Back to live**. Targeted and service checks leave unrelated addresses at their last known state.

Completed scans from v0.5.0 onward produce compressed snapshots. They expire after 30 days and omit credentials, notes and previews. Site history and DNS backups have separate retention rules. More frequent scans use more disk space.

<a name="tri-action"></a>

## Tips & Notes

Open **Tips & Notes** in the sidebar. Use the [Detection Library](detections.md) to see all 328 checks, including ones that have never matched, and to switch them on or off.

- **Tips** shows independent findings for each record. Select the family under a tip to open its exact check. **Mark reviewed** moves only that finding to **Reviewed**. Reopen it there while the condition persists.
- **Copy brief** opens a preview for sharing the observation and next steps. Including the record address or name is optional. Private notes stay out of the brief.
- **Add note** lets you select a record or open the note icon beside it. Choose **Info**, **Issue** or **Improvement**, set a priority, and optionally add next steps and a reference link. A green note icon indicates a saved note.
- A website note follows its exact endpoint and destination. A service matches on IP, service, transport and port. A DNS entry matches on name, type and value. A changed destination keeps the old note under **Previous record**. Disabling an integration hides its notes until enabled again.

Device notes follow the IP address. Confirm who holds a reassigned address before using an older note. Workspace notes apply to FrostScope itself. Notes are visible to anyone signed in to this dashboard. They stay in the local database and its backups. Website reports include note text only when you select **Notes**. Reviewing a tip never contacts an agent or applies changes to devices or DNS.

## Services

Enable **Settings → Services → Check known devices**. The list covers devices in the directory and any individual in-scope addresses you add. Choose presets or use **Add service** for a custom TCP name and port. **Verify** checks the definition locally. Select **Add to table** or **Apply to table**, then **Save settings**. Each combination of transport and port can be enabled once, up to 32 checks. Disabling a row keeps its port and history.

Checks run after a full or scheduled scan or when you select **Check services**. A targeted web check stays separate. Exclusions apply across the directory.

- A TCP response means a connection was accepted. A port alone cannot confirm the server software or login access.
- SNMPv3 uses an [engine discovery request](https://www.rfc-editor.org/rfc/rfc3414#section-4). Only a matching reply counts. Silence, filtering or timeouts show as **Unknown**.

Use **Responding** for current results, **All-time seen** for previous successes or **Never seen** for checks that have never succeeded. **All results** includes older, excluded and unmonitored checks.

## Import and export

**Settings → Data → Export data** lets you choose a dataset, CSV or standalone HTML, and the columns to include. Websites and Services can export the current filters. Network exports can cover filtered devices, a single /24 or the full scope. Snapshots can include the scan number and UTC time.

For a later website import, keep **Endpoint** and **HTTP status at /** in the CSV. Use **Data → Import CSV** to add historical entries from an earlier report or FrostScope export. Import leaves settings and live checks intact. For a full restore, see [backups](maintenance.md#backups).

**Scan history** shows the latest 100 runs. **Activity** shows 250 recent changes. Exports include older retained rows. For application and scanner diagnostics, see [logs](maintenance.md#logs).
