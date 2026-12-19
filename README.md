# FrostScope

FrostScope keeps a directory of the HTTP and HTTPS services on your home networks. It runs in one Linux container with a persistent SQLite volume. Use it from your LAN or VPN. The dashboard uses plain HTTP, with no Cloudflare account, certificate setup or external assets.

## Installation

Use a Docker Standalone host with routes to the private networks you want to check. If it runs on a different VLAN from your desktop, its view may differ. FrostScope does not need privileged mode, host networking, a Docker socket or a separate database.

### Portainer without registry credentials

1. From [the latest release](https://github.com/2004lkw/FrostScope-LAN/releases/latest), download **portainer-offline.yaml** and the image archive matching the server. Choose **amd64** for 64-bit Intel or AMD and **arm64** for a 64-bit ARM host such as a Pi running 64-bit Linux. Keep the archive compressed.
2. In [Portainer → Images → Import](https://docs.portainer.io/user/docker/images/import), upload the matching archive to the Docker environment that will run FrostScope.
3. In [Stacks → Add stack](https://docs.portainer.io/user/docker/stacks/add), name the stack **frostscope**, select **Upload** and choose the YAML file. Leave image re-pulling off for this offline install.
4. Under **Environment variables**, set **FROSTSCOPE_LAN_IP** to the LAN address of the Docker host.
5. Click **Deploy the stack**. Find the one-time setup code under **Containers → FrostScope → Logs**. Open `http://YOUR-HOST-IP:4443`, enter that code and create a unique passphrase of at least 12 characters. Codes expire after 15 minutes. Restart the container for a new code if setup is still pending.

| Variable | What to enter |
| --- | --- |
| `FROSTSCOPE_LAN_IP` | Docker host LAN address, for example `192.168.50.20` |
| `FROSTSCOPE_PORT` | Optional HTTP host port. Defaults to `4443` |

HTTP traffic includes your dashboard passphrase, session and directory data without transport encryption. Use a trusted private network or an encrypted VPN and a dedicated passphrase. Do not forward this port to the internet. Linked sites control their own certificates, access requirements and browser warnings.

### Registry and Compose alternative

Use [compose.yaml](compose.yaml) instead of the offline YAML if Portainer has access to the GHCR image. The release uses the versioned image `ghcr.io/2004lkw/frostscope-lan:0.7.2`. For command-line installation, sign in to [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry), set the Docker host LAN address above, and run `docker compose up -d`. To build entirely from a local checkout use `docker build -t ghcr.io/2004lkw/frostscope-lan:0.7.2 .` followed by `docker compose -f portainer-offline.yaml up -d`.

### Dashboard sign-in and changing an existing port

The default stack uses a salted scrypt hash in `/data/dashboard.scrypt`. Change it under **Settings → Dashboard sign-in**. This file stays outside the database and its exports. Protect the persistent volume and container logs. An optional [Docker secret](https://docs.docker.com/compose/how-tos/use-secrets/) can supply the initial or replacement passphrase. Grant the service read access to the secret and set `FROSTSCOPE_PASSWORD_FILE` in its environment to the mounted file path. The file must be readable by UID 10001. Restart to apply file changes. Use one password source at a time.

Existing installations can install the signed app update first. Starting v0.2.1 with the old `FROSTSCOPE_PASSWORD` automatically saves the hash once. Sign back in, then remove the variable from both the stack YAML and Portainer environment. The saved hash takes precedence over the legacy value. Redeploy with the same volume and rotate the passphrase, since previous stack versions may retain the old one. A rollback to v0.2.0 needs its original password environment variable.

An application update cannot change Docker port publishing. Set `FROSTSCOPE_PORT` to the desired host port in the existing stack, or change the host side of the port mapping. Keep the internal port at 8720. Use HTTP on the new port unless you have set up TLS separately.

## First run

Review **Settings → Network scope**. To bring across an earlier scan, use **Data → Import CSV** before the first scheduled run. Imported records start as historical entries. The import accepts the original web endpoints report and FrostScope CSV exports. It does not restore preferences or overwrite live checks.

Select **Save settings** to complete setup. Automatic scans then begin when due. Turn off **Automatic scans** before saving for manual-only operation. **Scan now** always uses the saved scope.

* The starting example covers `192.168.50.1–192.168.50.254` on 16 common web ports every 60 minutes. Adjust it to your network before saving. Known sites are checked first. One scan runs at a time. If a run outlasts its interval the next scan waits for it to finish.
* Enter comma-separated private IPv4 addresses, inclusive ranges, or CIDRs. Ports accept single values and ranges. Each job is limited to 4,096 IPs, 256 ports and 135,000 combinations. Raw print ports 9100–9102 are reserved. Use only on networks you manage.
* **Targeted scan** accepts a subset of the configured addresses and a one-time list of web ports. For example, enter `192.168.50.20-192.168.50.22` and `443, 8080-8082`. This does not change the schedule. A site outside the scheduled ports is retained in history until you add that port for regular checks. Stop an active scan before running another.
* The **⊘** button excludes an IP and port while keeping its history. Use **All-time seen → Excluded** to resume it, or remove an entire IP or range from Settings. An already started request may finish after you exclude a site.
* **Online** means a web response was received. Sign-in challenges, redirects and error statuses count. The **Pages & sign-ins** filter narrows this view. After one failed check the status is **Missed**, then **Offline** after two by default. Checks of other sites do not count as failures.
* Each IP and port has one current record. Protocol, title, status and availability changes appear on the details page. The same machine can present many addresses. Sites that only work with a particular hostname, mutual TLS, unsupported web protocols or other ports may be missed.

## Schedule

**Settings → Schedule → Interval** accepts hours, minutes and seconds. The minimum is one second and the maximum is 30 days. A full scan restarts the interval. An existing interval of 90 minutes appears as 1 hour and 30 minutes after upgrading.

Choose **Days & time** to run every 1–365 days at a wall-clock time. Review the time zone before saving. The first run uses the next occurrence of that time. Later runs count calendar days from that first run. Manual checks leave this date intact. A missed run catches up once. A time in a daylight-saving gap moves forward through the gap, and a repeated time runs only once.

## Mobile navigation

During a scan, FrostScope polls for new results roughly every three seconds. The open phone menu keeps its scroll position while counts update. Select a page, tap outside the menu, use **Close menu** or press Escape to dismiss it. Results catch up when you dismiss the menu.

## Full network and Network map

**Full network** groups results by IP. Choose a subnet or all networks, then search for an IP, name, website, service or port. Select an IP for details. The default view includes responding, previously seen and named addresses. Select **All addresses** for every IP in scope or **DNS without response** to find named addresses with no current positive check.

**Settings → Network scope → Reverse DNS** uses the container’s resolver for responding addresses, once per IP per scan. A five-second budget limits delays. Deferred addresses get priority later. A failed lookup leaves the last good name labeled as cached. Name changes appear in **Activity**. Custom names stay separate. If you use different DNS servers for different subnets, your resolver needs to route their reverse zones.

With Pi-hole Sync enabled, **Fetch & compare** supplies local names and aliases from registered servers. These can include last known records from an offline server. Names alone never count as a response. Discovery never writes to DNS.

**Network map** shows a 16 × 16 grid per /24. Select a square for details. Toggle Web, Services, Ping and DNS individually. Split colors show multiple responses. A violet outline marks an address with a DNS name. The longest consecutive stretch without a response appears below each grid.

### Device favorites

Star an address in **Full network** to pin it to **Home**, including a device known only by a DNS record. Choose **Favorites** in the device filter to narrow the list. Select an IP on the table or map to see its DNS names and star individual responding websites. Device stars follow the IP address, so check the name when a DHCP lease changes. Starring a device never marks all its websites as favorites. Star controls are available in the live view.

### 30-day history

Choose **30-day history** in either network view. Pick a date and a completed scan to browse the network as it appeared then. Switch views or export a snapshot to CSV or HTML. **Back to live** returns to current results. Targeted and service checks leave other addresses and ports at their last known state. Only completed scans from v0.5.0 onward produce snapshots.

The application compresses these snapshots and expires them after 30 days. Faster schedules use more disk. Existing website, service and scan history and DNS backups keep their separate retention rules. Snapshots omit page previews, credentials and notes. **Clear inventory and history** removes network snapshots as well.

### Container ping permission

**Settings → Network scope → Ping devices** uses an unprivileged [Linux ping socket](https://docs.kernel.org/networking/ip-sysctl.html#ip-variables). A missing `ping` command is normal. A permission failure appears as **Unavailable**. A full or targeted scan sends one echo per included IP. A service check limits pings to known devices selected for that run.

Both stack files include the following under the `frostscope` service for group 10001. For an existing stack, check that it uses its own [Docker network namespace](https://docs.docker.com/reference/cli/docker/container/run/#sysctl) before adding these lines. Keep the named volume and port, then redeploy from Portainer when idle. Avoid applying this to shared or host networking.

```yaml
    sysctls:
      net.ipv4.ping_group_range: "10001 10001"
```

An in-app update cannot change Docker permissions. A new scan refreshes earlier unavailable checks. The standard stack drops all Linux capabilities.

## The directory

**Website** shows the detected page title. **Custom name** is a separate field. Click a name or dash to edit it. Use **Named** or **Needs a name** to filter your work.

For redirects, FrostScope follows up to five safe hops on the same IP, including a switch to HTTPS on an allowed port. It uses the verified destination URL, title, status and preview. Details and exports retain the original address and response. It skips host changes, excluded ports, HTTPS downgrades, queries, sensitive paths and loops. If a destination cannot be verified the original link remains available. A new scan refreshes older results.

Use **Websites** for the combined directory and **All-time seen** for every record, including excluded and offline sites. Search names, notes, categories, IP addresses, HTTP statuses and ports. Select the information icon to see the site’s timeline, label it, add notes, or run a check for just that site. All external website links open in a new tab.

Star a site to add it to **Home** and drag favorite tiles to reorder them. Disable **Personal homepage** to hide Home and its overview.

### Website screenshots

The basic stack works on its own with lightweight page excerpts. For rendered screenshots, install the optional Chromium service once. The dashboard and its signed in-app updates work with either setup.

- **New install** — Use [compose-browser.yaml](compose-browser.yaml) for a registry install. For offline Portainer, import both `FrostScope-ARCH.tar.gz` and `FrostScope-browser-ARCH.tar.gz` for your architecture, then use [portainer-browser.yaml](portainer-browser.yaml). The IP address and port options are the same as above.
- **Existing install** — Back up the volume, install the dashboard update, and import the browser archive if using offline images. In your existing stack editor, copy the `frostscope-browser` service, add the browser dependency and the `frostscope-browser:/run/frostscope:ro` mount under the dashboard, and add the named volume at the bottom as shown in the matching file. Keep your existing dashboard image, port, volume, settings and stack name. Redeploy when idle. In-app updates cannot create containers.
- **Settings → Workspace** shows **Browser connected** when the shared socket exists. Hover over a monitored website or tap its eye button. Select an image to enlarge it. Details include the capture time, refresh button and a per-site opt-out. With **Approve per site**, use **Capture screenshot** for each desired site.
- **Refresh every (hours)** defaults to 24 hours for previously captured sites. Set 0 to refresh manually. The latest successful capture remains available offline. **Excerpts only** clears screenshots. Disabling website previews clears both screenshots and excerpts. Images are private to the dashboard and included in database backups. The image cache is capped at 96 MiB.

The browser has no network, published port, Docker socket or inventory mount. It runs as a non-root process in a dedicated container. FrostScope supplies the verified page and permitted same-origin static assets over a shared Unix socket. It sends anonymous GET requests without saved browser sessions. Private HTTPS sites can use self-signed certificates for these anonymous requests. The site may show a login screen. External fonts, remote scripts, interactive logins, API calls and unsupported redirects may leave some pages incomplete. Choose per-site approval for sensitive devices. Use a current browser image and keep your host patched.

**Export** downloads a CSV or self-contained HTML file for either the filtered list or all known websites. **Scan history** shows the latest 100 runs, while **Activity** shows 250 recent changes. The site’s own history is retained. A database grows with use, so monitor volume free space.

## Optional services

Enable **Settings → Services** to check devices in your web directory and any individual device IPs you supply within your network scope. The service list has its own **Check services** button and also runs after a full or scheduled scan. A targeted web check stays separate. No services are checked until enabled. Use the service table to choose rows and adjust ports. Switching a row off preserves its port and history. The same IP and port exclusions apply across the directory.

The table has 25 presets. All 21 new presets, including IIS HTTP, IIS HTTPS, LDAP and LDAPS, start off. Choose **Add service** and enter a preset name or a custom TCP name and port. **Verify** checks the definition locally. Use **Add to table** or **Apply to table**, then **Save settings**. A custom name describes what you expect on that port. A successful connection on an IIS or LDAP port is not proof of which server is running. Each transport and port can be enabled once. Up to 32 checks can be enabled at a time.

**SSH**, **Telnet** and **RDP** use a TCP connection check on ports 22, 23 and 3389 by default. Open means the port accepted a connection. This cannot identify the application or verify login access. **SNMPv3** uses an empty [engine discovery request](https://www.rfc-editor.org/rfc/rfc3414#section-4) on UDP 161. No passwords or community strings are used. Only a matching report counts. Silence, filtered responses and timeouts are **Unknown**. Service checks preserve first and last response times, per-run results and CSV/HTML exports.

Services opens on **Responding**. This view includes monitored ports that were open or returned a matching SNMPv3 reply at their last check. Pick a service to limit the counts, results and filtered exports to that service. **All-time seen** retains previous responses even if a later check failed. **Never seen** shows checks that have never succeeded. **All results** also includes older, excluded and unmonitored checks. Use **Export** for the current filters or for the entire service history.

## UniFi Insights

Optional, disabled by default. The dashboard, map, names, screenshots, Pi-hole Sync and favorites all work independently.

1. Save **Settings → Plugins → UniFi Insights**. Open **Tools → UniFi Insights → Add console**.
2. In each console, create a local key in **UniFi Network → Integrations**. Grant the minimum access for reading sites and clients. See [Ubiquiti’s official API guide](https://help.ui.com/hc/en-us/articles/30076656117655-Getting-Started-with-the-Official-UniFi-API). A Site Manager cloud key will not work here.
3. Enter a location, the console’s private IPv4 address (optionally with an HTTPS port), and the local Network key. Protect the dashboard connection when entering credentials. For self-signed consoles, use **Read fingerprint** and independently verify the SHA-256 value against the console certificate before pasting it in. The fingerprint lookup never sends a key. A change to the address or certificate requires re-entering the key.
4. Choose **Test connection**, then **Save console**. Repeat for each location. Use **Refresh all**, refresh a single console, or turn off the default 15-minute refresh for manual use. There is no fixed console count. At most three refresh concurrently.

FrostScope uses GET requests to the local Network integration API on each console. It reads visible sites, connected clients, adopted devices and enabled A/CNAME policies where supported. Availability depends on Network version and key permissions. Unsupported optional endpoints show a warning. There are no DNS writes, device changes, cloud connections or additional scan targets from this plugin. Only in-scope, non-excluded IPv4 addresses appear.

**Full network** can search by name, location, model or MAC. The map’s orange dot represents a connected UniFi device. Scanner status remains independent. Failed refreshes retain the last known device details. Cached devices lose connected status after a failed poll or 30 minutes without a fresh observation. Review duplicate MAC mappings and DNS differences before acting. The add-on keeps recent arrivals, moves and renames for 30 days after its first comparison.

### Client MAC addresses and Wi-Fi

**Full network** and **UniFi Insights** show separate **MAC address**, **Signal** and **Band** columns. Select the copy icon beside a MAC to copy just that address. If your browser blocks clipboard writes, use its Copy command on the selected text. When several clients share an IP, each has its own row. The signal score runs from 1 to 5 bars. The band is 2.4, 5 or 6 GHz when reported. Click an address for dBm and the observation time. **Wi-Fi clients** and **Wi-Fi · 1–2 bars** in UniFi Insights filter the list. You can search by band, select these fields for CSV or HTML export, and inspect earlier readings in saved network views.

FrostScope uses the following display scale based on [Ubiquiti’s signal strength guidance](https://help.ui.com/hc/en-us/articles/32064585817495-WiFi-Troubleshooting-Guide). Signal is measured at refresh time and can change between refreshes.

| Bars | Signal (dBm) |
| --- | --- |
| 5 | −60 or stronger |
| 4 | −70 to −61 |
| 3 | −75 to −71 |
| 2 | −80 to −76 |
| 1 | Below −80 |

When data is missing, FrostScope can use one additional read-only [client statistics request](https://unifi-api.hexdocs.pm/UnifiApi.Network.ClientsLive.html) per site on the same console with the same API key. Some UniFi versions or permissions restrict this endpoint. Missing readings stay unavailable. There is no fallback to a password or cloud login. The lookup uses the site and MAC, or a unique same-site IP when the client has no MAC. It never creates extra clients. The current view hides readings for stale or disconnected clients.

Turning off the plugin hides its tools and fields and stops refreshes. Saved keys remain encrypted in `unifi-controllers.enc` alongside `unifi-controllers.key` in the data volume. Protect both files. Database backups include cached inventory, never the console keys. Removing a console clears its live cache and stored credentials. Historical snapshots can retain older data until expiry.

## Pi-hole Sync

This optional plugin uses the [Pi-hole v6 API](https://docs.pi-hole.net/api/). It only manages **local DNS hosts and CNAME records**. It leaves adlists, DHCP, clients, query history, blocking settings and upstream servers alone.

1. Enable **Settings → Plugins → Pi-hole Sync** and save settings. Open **Tools → Pi-hole Sync → Servers → Add server**. You can add up to 16 servers without changing Portainer.
2. Enter an optional name and a private IPv4 address, such as `192.168.50.10`. A bare IP uses HTTP. You can also paste a URL such as `https://192.168.50.10:8443/admin/`. For a private HTTPS certificate, enter the verified leaf certificate's SHA-256 fingerprint, with or without colons.
3. Choose **Password** for a [Pi-hole v6 password or application password](https://docs.pi-hole.net/api/auth/). Pi-hole v6 does not use a username. Choose **No authentication** only for a server that already allows anonymous access. This clears the stored password on save and leaves Pi-hole's own settings unchanged.
4. Select **Test connection** to check DNS read access, then **Save server**. Testing makes no DNS changes and saves no snapshot. You can save a server while it is offline. Editing a name preserves the password when the field is blank. Changing the address or certificate pin requires re-entering the password.
5. Select **Read only** on any server you want to protect. Use **Fetch & compare** to read each server and save its local records. **DNS records** shows one column per server with conflicts, missing entries and last known values for offline servers. Click **Conflict** to compare the values.

### Checking the age of a record

**Last seen** and **Seen by** in the DNS table and CSV use the newest successful ping, web response, service observation or connected UniFi report when enabled. Select the time for matched addresses and recent evidence, including ports. A timeout, saved DNS name or reverse lookup alone never refreshes the timestamp. Aliases resolve within each server’s saved records. A device can have a new owner at the same IP.

Filter by age (7, 30 or 90 days), **Never seen in scope** or **Untracked or uncertain**. Ambiguous records, unresolved aliases, IPv6 records and out-of-scope addresses stay out of the age-based cleanup filters. A missing response alone is insufficient reason to delete DNS. Review changes before committing.

### Review and commit

* **Sync missing** proposes adding absent A, AAAA and CNAME records in both directions. Sources must be online. Different values for the same name and type, incompatible aliases and different CNAME TTLs are conflicts. A and AAAA records can coexist. Sync skips conflicts and records held after deletion.
* **Add record**, **Edit**, **Delete** and **Delete selected** stage a draft. Edit removes the exact original record and adds its replacement. Other names on the same hosts line stay intact. **Import CSV** stages additions from `Name,Type,Value` columns or a server backup CSV. Use **Export CSV** for the comparison table.
* In **Apply to**, select one or more destinations. All writable servers start selected. **Review changes** shows exactly what each server would receive. Confirm with **Commit changes** within five minutes. Discarding a draft leaves DNS untouched. Drafts stay in this browser tab until submission, reload, sign-out, a server-list change or disabling the plugin.
* **Backups & history** shows changes and saved server copies. Download CSV or JSON, or use **Restore record** to stage one saved entry. **Review retry** lets you confirm a pending change after a fresh comparison. Nothing retries automatically.

Sync requires configuration write access. Pi-hole restricts application passwords by default. Review [app_sudo](https://docs.pi-hole.net/ftldns/configfile/#app_sudo) before allowing broader permissions. Docker-managed settings can be read-only. A successful connection test verifies reads only.

Disabling the plugin in Settings removes the tool and blocks its page, server actions and DNS downloads. Enabling it again restores the saved list and downloads. Removing a server from FrostScope keeps its backups and leaves the Pi-hole untouched.

FrostScope backs up current records before writing, checks again for changes, and verifies each result. An offline destination or an unverified write remains pending. Records deleted through FrostScope are held out of future additive syncs to prevent an offline server from reintroducing them. Explicitly add or restore the record on the affected servers to release the hold. A deletion made directly in Pi-hole has no such protection.

Avoid concurrent edits while committing. Pi-hole can briefly restart DNS after a change. A commit can succeed on one server and fail on another. Refresh and review the results before retrying.

**Storage and upgrades.** FrostScope encrypts the server list and passwords in `/data/pihole-servers.enc` using `/data/pihole-servers.key`. Protect and back up the whole volume. Anyone with access to both files can decrypt the list. The database backup includes DNS snapshots but excludes these two files. FrostScope never returns a saved password to the dashboard. Use HTTPS where available. HTTP sends credentials unencrypted on each HTTP connection, including from your browser to FrostScope.

Existing stack entries remain usable until the first save or removal in Pi-hole Sync. That edit saves the entire resulting list in the volume. Future stack changes will no longer override it. Verify the saved entries before removing old environment variables from Portainer or switching to the new Compose template. Versions before v0.4.0 only read stack entries.

## Exports

Open **Settings → Data → Export data** to select Websites, Full network & map, Service results (when enabled), Scan history or Activity. Choose CSV or standalone HTML, then pick columns. The website and service pages can export the current filtered view. Network exports can cover a filtered device list, one /24 or the entire scope. Snapshot exports offer the scan number and capture time in UTC. History and activity exports include older rows beyond the dashboard display limit. For a future website reimport keep **Endpoint** and **HTTP status at /** in the CSV.

## Logs

Open **Logs** below **Scan history**. Choose **Combined**, **Application** or **Scanner**, select a level and search by message or scan number, such as `Scan #42`. Select a recent scan number to view its results. Live updates pause when you browse older pages. **Refresh** returns to the latest entries. **Export CSV** includes every retained entry matching the filters, with timestamps in UTC.

The dashboard keeps up to 5,000 entries across both sources in the data volume. Recording starts with v0.3.1. Application entries cover startup, sign-ins, settings, Pi-hole operations and updates. Scanner entries summarize each run, including progress, cancellations, interruptions and unavailable ping checks. The viewer requires a dashboard session. It excludes credentials, setup codes, raw HTTP responses, DNS records and signed download links. For faults before the dashboard starts, check the container log in Portainer.

## Backups and upgrades

**Settings → Data → Backup database** downloads the SQLite directory including history, previews, notes, preferences and saved DNS records. Keep backups and exports private. Container environment variables, including passwords, need their own backup.

### Clear inventory and history

In **Settings → Data**, choose **Clear inventory and history** and type `CLEAR`. This permanently removes websites, custom names, notes, favorites, previews, service and ping results, scan runs, scanner logs and activity. It keeps your configuration, exclusions, application logs, dashboard sign-in and DNS snapshots. Active operations must finish first. An interval schedule waits one full interval after a reset. Calendar schedules keep their dates. Save a database backup first if you need a copy.

For a one-time administrator reset on redeployment, the optional container environment variable `FROSTSCOPE_CLEAR_INVENTORY_ONCE` accepts `CLEAR-` followed by a unique 32-character lowercase hex ID. This is destructive on startup. It is absent from standard stacks. A marker in the database prevents the same ID from clearing the same database twice. Remove the variable after use and before restoring an older backup.

### First upgrade from 0.1.0

Take a database backup and wait for active scans and DNS sync to finish. Import the correct archive under **Images → Import**. Edit the **existing** stack, change only the image to `ghcr.io/2004lkw/frostscope-lan:0.7.2`, leave **Re-pull image** off and choose **Update the stack**. Preserve your port, environment variables, stack name and named volume. Sign back in and confirm your saved settings. Services and automatic updates start off.

### In-app updates

Use **Settings → Updates → Check for updates** to contact the public GitHub Releases API. Check release notes and back up your database before installing. **Update now** downloads a signed, compatible application bundle. **Automatic updates** saves immediately and opts into daily checks and installation when scans and DNS operations are idle. Checks send no directory, network, account or Pi-hole configuration. As with other HTTPS connections, GitHub can see the source address. The dashboard stays on your LAN. The updater needs neither a Docker socket nor registry credentials.

The container verifies an Ed25519 signature, version and runtime before launching the app. The bundled launcher checks startup locally and falls back if it fails. Sign in again after each restart. Once an update succeeds, **Roll back** returns to the previous application and disables automatic installation. Rollback keeps current data. The application version can be newer than the Docker image. Changes to the launcher, base runtime or dependencies require a fresh Docker image in Portainer. Store only backwards-compatible data changes in app-only updates.

Keep the same stack name and named volume across upgrades. Import the new archive and update the image tag for offline installs, or pull the new version from GHCR. Redeploy the stack without deleting the volume. For a full restore, stop FrostScope, preserve the current volume, and copy the backup as `frostscope.sqlite3` into a new empty data volume owned by UID/GID 10001. Mount that volume at `/data` and start FrostScope. The CSV import is for discovery history only.

### Troubleshooting updates

Check **Settings → Updates** or **Logs → Application** for the failing hostname and error. For a DNS failure, check whether the container's DNS server received the lookup and whether its upstream resolvers replied. Release metadata uses `api.github.com`. Downloads use `github.com` and GitHub's asset hosts. If DNS succeeds but HTTPS fails, check outbound TCP 443, the system clock and certificate trust. A GitHub rate limit or release error has a separate HTTP status. Keep certificate and signature verification enabled.

After correcting the cause, select **Check for updates**. With automatic updates enabled, a successful manual check can also trigger installation while idle. The automatic checker retries failed network requests after an hour. Successful checks retain the normal daily schedule.

## Development

Use Python 3.13 and install `requirements.txt`. On systems without a time-zone database, such as Windows, also install `tzdata`. Run `python -m frostscope`. Local development binds to loopback by default and prints a one-time code on initial setup. The container uses port 8720 internally. Start with a new data directory by setting `FROSTSCOPE_DATA`.

Run `python -m unittest discover -s tests -v` for the local suite. The Verify workflow also checks JavaScript syntax, starts the Compose stack, and tests password and anonymous access plus a two-way DNS merge on two isolated Pi-hole containers. The release workflow builds and smoke-tests both image architectures and publishes versioned images and downloadable archives for each stable tag. The application bundle signing key is read from the release workflow’s Actions secret. Only the public verification key ships with the image.
