# FrostScope v0.5.1

## Mobile menu fix

FrostScope keeps the phone menu open and remembers your scroll position while a scan runs. The website count updates in place. Close the menu to see current results, or select a page. You can also tap outside the menu or press Escape.

This update includes the following features from v0.5.0.

## Full network and 30-day history

- Open **Full network** for a searchable list of IPs, custom names, reverse DNS, cached Pi-hole names, ping, websites, services and first/last sightings.
- Pick **30-day history** on the list or map to revisit a completed scan and export its results. History starts with the first completed scan on v0.5.0 or later.
- Reverse DNS uses the container’s resolver for responding IPs. Turn it off under **Settings → Network scope**. Discovery never writes to DNS.
- Ping permission failures now show as **Unavailable**. Settings shows whether the container can open an echo socket. Hover previews are labeled as page excerpts.

## Pi-hole Sync

- Use **Fetch & compare** to see each local record across all registered Pi-hole v6 servers. Compare conflicts and see the last known records on offline servers.
- Stage additions, edits, deletions or a CSV import. Pick destinations, review changes for each server, then commit. **Sync missing** uses the same review step. Protect individual servers with **Read only**.
- Open **Backups & history** to download copies, restore a record or review pending changes. Offline changes require an explicit retry. Additive sync skips held deletions.

## Upgrade

Back up the database and your data volume. When jobs finish, choose **Settings → Updates → Check for updates → Update now**. Sign in after the restart. Automatic updates can install while idle. Existing Pi-hole servers and the application data volume stay in place.

The new Compose files limit unprivileged ping sockets to group 10001 in FrostScope’s own network namespace. Existing stacks with working ping need no Docker changes. If ping is blocked, follow the [container permission guide](https://github.com/2004lkw/FrostScope-LAN#container-ping-permission). In-app updates cannot change Docker settings.

See the [installation guide](https://github.com/2004lkw/FrostScope-LAN#installation) or [Pi-hole Sync guide](https://github.com/2004lkw/FrostScope-LAN#pi-hole-sync).
