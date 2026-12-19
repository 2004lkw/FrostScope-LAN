# FrostScope v0.7.0

- **Full network favorites** — Star an address, even if DNS is its only identifying information. Find it on Home or filter by Favorites. Open an IP to star a specific website separately.
- **Pi-hole Sync** — See when a device last responded and what answered. Select a time for the details. Filter by age or missing observations and review the evidence before deleting entries. The CSV includes the same information. No automatic cleanup.
- **UniFi Insights** — An optional read-only integration for multiple local consoles and their sites. Enable it under Settings → Plugins, then add consoles under Tools. Full network, the map, DNS history and exports gain extra details when enabled. Standalone installations need no UniFi equipment.

Use **Settings → Updates → Check for updates → Update now**. Existing stars, labels, scans, settings and Pi-hole backups stay in place. See the [UniFi setup guide](https://github.com/2004lkw/FrostScope-LAN#unifi-insights) for local API keys and certificate verification.

The [optional screenshot browser](https://github.com/2004lkw/FrostScope-LAN#website-screenshots) introduced in v0.6.0 is unchanged. Its first installation requires a one-time Portainer stack edit. In-app updates support the standalone dashboard and the two-container stack.
