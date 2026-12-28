# FrostScope

FrostScope finds websites and services on your private network. Give a dashboard a name, save it as a favorite, or look up when an offline site last responded. It runs in one Docker container and keeps its history in a local volume.

[Installation](docs/installation.md) · [User guide](docs/guide.md) · [Add-ons](#optional-add-ons) · [Updates and backups](docs/maintenance.md) · [Releases](https://github.com/2004lkw/FrostScope-LAN/releases/latest)

![FrostScope website directory showing detected titles, custom names, addresses and last response times](docs/images/websites.jpg)

## Install with Portainer

1. Download `portainer-offline.yaml` and the **amd64** or **arm64** app archive for your Docker host from the [latest release](https://github.com/2004lkw/FrostScope-LAN/releases/latest).
2. Use **Images → Import** for the archive. Under **Stacks → Add stack**, name the stack `frostscope` and upload the YAML.
3. Set `FROSTSCOPE_LAN_IP` to the Docker host’s LAN address. Leave image re-pulling off and deploy.
4. Open `http://YOUR-HOST-IP:4443` and enter the setup code from the container logs. Set a passphrase and review **Settings → Network scope** before saving.

Keep the HTTP dashboard on a trusted LAN or VPN. For [Docker Compose](docs/installation.md#docker-compose) or [website previews](docs/installation.md#website-screenshots), see the installation guide.

## Explore your network

| Full network | Network map |
| --- | --- |
| [![Device names, DNS, ping, websites and services grouped by IP](docs/images/full-network.jpg)](docs/images/full-network.jpg) | [![Two sample subnets with color-coded responses](docs/images/network-map.jpg)](docs/images/network-map.jpg) |
| Search by name, IP or service. | Zoom from a subnet to an address or revisit a scan from the past 30 days. |

*All screenshots use sample data.*

[Tips & Notes](docs/guide.md#tri-action) groups recommendations and admin notes. Browse all 328 checks and choose which to use in the [Detection Library](docs/detections.md).

## Optional add-ons

- [Pi-hole Sync](docs/pi-hole-sync.md) compares local DNS records across servers and lets you review changes before applying them.
- [UniFi Insights](docs/unifi-insights.md) adds device names, copyable MAC addresses, Wi-Fi signal strength and band from your consoles.

Enable either add-on under **Settings → Plugins**.
