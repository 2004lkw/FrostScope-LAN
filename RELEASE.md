FrostScope v0.2.1 fixes misleading service counts and separates responding ports from unsuccessful checks.

- **Services** opens on **Responding**. Closed, unknown, excluded and unmonitored results stay in history.
- Selecting RDP, SSH, Telnet or SNMPv3 limits the counts to that service. Use **Never seen** to review ports that have never responded.
- **TCP open** means a port accepted a connection. The application using the port is unverified.
- CSV and HTML exports can follow your filters or include all service results.
- New Docker stacks publish HTTP on port 4443 and store a salted scrypt hash outside the inventory database. A mounted password file is also supported.
- Settings can clear inventory and history while retaining configuration, exclusions and DNS backups. Updates preserve existing records by default.

### Updating from v0.2.0

Use **Settings → Updates → Check for updates → Update now** and sign back in after the restart. This signed update works with the v0.2.0 Docker image. Automatic updates will pick it up at the next scheduled check while idle. Your current dashboard passphrase is migrated automatically on first start. To switch the host port and remove the legacy password variable from Portainer, follow the [migration guide](https://github.com/2004lkw/FrostScope-LAN#dashboard-sign-in-and-changing-an-existing-port).

### Upgrading from v0.1.0

1. Wait for scans and DNS sync to finish and download a database backup from Settings.
2. Import the matching Docker archive below. In the existing stack change the image to `ghcr.io/2004lkw/frostscope-lan:0.2.1`. Preserve the port mapping, volume, environment and stack name. Leave image re-pulling off.
3. Update the stack and sign in again. Refresh older results with your next scan. Enable **Services** or **Automatic updates** in Settings if desired. Future compatible app releases can be installed in Settings. The launcher handles the signed `.fsu` asset automatically.

### Install with Portainer

1. Download **FrostScope-amd64.tar.gz** for Intel or AMD, or **FrostScope-arm64.tar.gz** for a 64-bit ARM host. Leave the archive compressed.
2. In Portainer, use **Images → Import** on the Docker host that can reach your networks.
3. Create a **Docker Standalone** stack with **portainer-offline.yaml**. Set **FROSTSCOPE_LAN_IP** to the Docker host's LAN IP and deploy.
4. Open **http://YOUR-HOST-IP:4443** on the LAN or VPN. Use the one-time code from the container logs to set a dashboard passphrase. Review **Settings**, optionally import an existing directory CSV, and save to start scheduled checks.

The registry version uses **compose.yaml** and requires GHCR access. Keep the dashboard on a trusted network. HTTP traffic is unencrypted. No cloud service, browser certificate installation, host networking or privileged container is required.

See the [setup guide](https://github.com/2004lkw/FrostScope-LAN#installation) for upgrades, backups and Pi-hole v6 configuration.
