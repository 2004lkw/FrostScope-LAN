# FrostScope v0.3.0

- **Network map** shows one /24 or all configured networks. Combine Web, Services and Ping layers, open address details and find the longest stretch without responses.
- **Ping devices** is on by default for addresses already included in a scan. An unanswered ping never hides a responding website or service. Unsupported ping checks and untested addresses stay distinct.
- **Scan progress** shows completed checks and separate counts for web responses, service responses and ping replies. Services is now directly below Websites in the sidebar.
- **Services** adds a searchable table with editable ports, 21 new opt-in presets and custom TCP checks. Verify checks the definition locally. An open port alone cannot identify IIS, LDAP or any other application.
- **Schedule** supports hours, minutes and seconds or a repeat period in days at a local time. Calendar schedules keep their time zone across restarts.
- **Settings → Data → Export data** offers five report types, row filters and column selection for CSV and HTML.
- The sidebar version opens GitHub in a new tab. Dashboard sign-in and Automatic scans have shorter labels.

## Upgrade

Existing v0.2.1 installations can use **Settings → Updates → Check for updates → Update now**. The signed application bundle works with the same image runtime. Back up the database first and allow active operations to finish.

For offline Portainer installs, import the matching Docker archive. Edit only the image tag on the existing stack to `ghcr.io/2004lkw/frostscope-lan:0.3.0`. Leave re-pulling off. Preserve the original volume, settings and port mapping. Sign back in with your existing passphrase. This update does not request an inventory reset.

New installations can follow the [Portainer guide](https://github.com/2004lkw/FrostScope-LAN#installation). The dashboard uses HTTP on the LAN or VPN. Keep backups and exports private.
