FrostScope v0.2.0 adds signed app updates, destination-aware website results, a separate Custom name column, Named and Needs a name filters, and optional SSH, Telnet, RDP and SNMPv3 availability checks.

### Upgrade an existing installation

1. Wait for scans and DNS sync to finish and download a database backup from Settings.
2. Import the matching Docker archive below. In the existing stack change the image to `ghcr.io/2004lkw/frostscope-lan:0.2.0`. Preserve the port mapping, volume, environment and stack name. Leave image re-pulling off.
3. Update the stack and sign in again. Refresh older results with your next scan. Enable **Services** or **Automatic updates** in Settings if desired. Future compatible app releases can be installed in Settings. The launcher handles the signed `.fsu` asset automatically.

### Install with Portainer

1. Download **FrostScope-amd64.tar.gz** for Intel or AMD, or **FrostScope-arm64.tar.gz** for a 64-bit ARM host. Leave the archive compressed.
2. In Portainer, use **Images → Import** on the Docker host that can reach your networks.
3. Create a **Docker Standalone** stack with **portainer-offline.yaml**. Set **FROSTSCOPE_LAN_IP** to the Docker host's LAN IP and **FROSTSCOPE_PASSWORD** to a unique passphrase of at least 12 characters. Deploy.
4. Open **http://YOUR-HOST-IP:8720** on the LAN or VPN. Review **Settings**, optionally import an existing directory CSV, and save to start scheduled checks.

The registry version uses **compose.yaml** and requires GHCR access. Keep the dashboard on a trusted network. HTTP traffic is unencrypted. No cloud service, browser certificate installation, host networking or privileged container is required.

See the [setup guide](https://github.com/2004lkw/FrostScope-LAN#installation) for upgrades, backups and Pi-hole v6 configuration.
