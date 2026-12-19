[FrostScope](../README.md) / Installation

# Install FrostScope

Use a Linux Docker host that can reach the private networks you manage. Choose **Portainer** for an offline image import or **Docker Compose** for a registry install. The standard stack runs one container and stores the SQLite database in the `frostscope-data` volume.

| Setting | Value |
| --- | --- |
| `FROSTSCOPE_LAN_IP` | Required. Use the Docker host’s LAN address. |
| `FROSTSCOPE_PORT` | Optional. The default HTTP port is `4443`. The container listens on `8720`. |

Keep the dashboard on a trusted LAN or encrypted VPN. Plain HTTP carries the passphrase, session and inventory without transport encryption. Use a unique passphrase and keep the port private.

## Portainer

1. Download [portainer-offline.yaml](https://github.com/2004lkw/FrostScope-LAN/releases/latest/download/portainer-offline.yaml) and the matching application archive from the [same release](https://github.com/2004lkw/FrostScope-LAN/releases/latest). Choose `FrostScope-amd64.tar.gz` for 64-bit Intel or AMD, or `FrostScope-arm64.tar.gz` for 64-bit ARM. Keep the archive compressed.
2. In the target Docker Standalone environment, select [Images → Import](https://docs.portainer.io/user/docker/images/import) and upload the archive.
3. Open [Stacks → Add stack](https://docs.portainer.io/user/docker/stacks/add). Name it `frostscope`, choose **Upload** and select the YAML file. Leave image re-pulling off.
4. Set `FROSTSCOPE_LAN_IP` under **Environment variables**. If the default port is busy, set `FROSTSCOPE_PORT` too.
5. Select **Deploy the stack**. Find the one-time setup code under **Containers → FrostScope → Logs** and continue with [first sign-in](#first-sign-in).

If Portainer can pull the image from GitHub Container Registry, use [compose.yaml](../compose.yaml) in place of the offline stack and skip image import.

## Docker Compose

Download [compose.yaml](https://github.com/2004lkw/FrostScope-LAN/releases/latest/download/compose.yaml) from the release. If your Docker host needs registry credentials, [sign in to GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry). Create a `.env` file next to the YAML and replace the example address with your Docker host’s LAN IP.

```dotenv
FROSTSCOPE_LAN_IP=192.168.50.20
FROSTSCOPE_PORT=4443
```

Run these commands in that directory.

```sh
docker compose up -d
docker compose logs frostscope
```

## First sign-in

Open `http://YOUR-HOST-IP:4443` using the host address and port you chose. Enter the code from the logs and create a passphrase of at least 12 characters. If setup is still pending and the 15-minute code expires, restart the container for a new code.

Review **Settings → Network scope** before selecting **Save settings**. For manual runs only, switch off **Automatic scans** first. The [user guide](guide.md) covers scheduling, exclusions, favorites and history.

### Change the port or passphrase

Change `FROSTSCOPE_PORT` in the existing stack and redeploy with the same volume. If editing the mapping directly, change only the host side. An in-app update cannot change Docker port publishing.

Use **Settings → Dashboard sign-in** to change the passphrase. FrostScope saves a salted scrypt hash in `/data/dashboard.scrypt`, outside the database. Protect the volume and setup logs.

For a managed passphrase, mount a [Docker secret](https://docs.docker.com/compose/how-tos/use-secrets/) readable by UID 10001, then set `FROSTSCOPE_PASSWORD_FILE` to its path in the container. Restart after changing the file. Use one password source at a time. See [older installations](maintenance.md#older-installations) for migration.

## Website screenshots

The standard stack shows page excerpts. To render screenshots, add the optional Chromium service.

- **New installation** — Use [compose-browser.yaml](../compose-browser.yaml) with registry access. For offline Portainer, import both `FrostScope-ARCH.tar.gz` and `FrostScope-browser-ARCH.tar.gz` for the host architecture and use [portainer-browser.yaml](../portainer-browser.yaml).
- **Existing installation** — [Back up the volume](maintenance.md#backups) and install the dashboard update first. Import the browser archive for an offline stack. Copy the `frostscope-browser` service, the dashboard’s dependency and `frostscope-browser:/run/frostscope:ro` mount, and the browser volume declaration from the matching YAML. Keep your current dashboard image, stack name, data volume, settings and ports. Redeploy when idle.

In **Settings → Workspace**, look for **Browser connected**. Hover over a website or tap its eye icon. Select the image to enlarge it. Site details show capture time, manual refresh and an opt-out. With **Approve per site**, select **Capture screenshot** for each site you want to preview.

FrostScope refreshes previously captured sites every 24 hours by default. Set **Refresh every (hours)** to 0 for manual refreshes. The latest successful image stays available offline. **Excerpts only** clears screenshots. Turning previews off clears both screenshots and excerpts. The image cache is limited to 96 MiB. Database backups include saved images.

The browser runs as a separate non-root container with networking disabled. FrostScope passes the page and permitted same-origin assets over a shared socket. Anonymous requests can use self-signed certificates. Sign-in screens, remote scripts, external fonts, API calls and redirects can affect the result. Use per-site approval for sensitive pages and keep the browser image current.

## Ping permission

The supplied stacks use an unprivileged [Linux ping socket](https://docs.kernel.org/networking/ip-sysctl.html#ip-variables). The container can run these checks without a `ping` command. A permission failure appears as **Unavailable**.

For an older stack, verify the container has its own [network namespace](https://docs.docker.com/reference/cli/docker/container/run/#sysctl). Only in that case, check for this setting under the `frostscope` service. Avoid applying it to host or shared networking.

```yaml
    sysctls:
      net.ipv4.ping_group_range: "10001 10001"
```

An in-app update cannot change container permissions. Keep the named volume and port, redeploy when idle, then refresh the results with a new scan.
