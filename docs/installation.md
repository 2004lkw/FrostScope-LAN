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

Hover over a website, select the eye icon or open its details. With **Automatic on first view**, FrostScope takes the screenshot for you. Each preview shows when it was captured. **Text excerpt** means only text is available.

### Automatic Chromium captures

**Updating an existing service in Portainer**

1. Install the dashboard update in **Settings → Updates**. The updater handles the dashboard separately from the screenshot service.
2. If your registry requires a sign-in, [load the service directly from GitHub](#load-the-screenshot-service-from-github) first. In Portainer, open the existing stack. Under `frostscope-browser` change `image` to `ghcr.io/2004lkw/frostscope-lan:browser-0.9.0`. Use `pull_policy: never` with a loaded image or `pull_policy: missing` if your host can pull from the registry. Keep the dashboard image, ports and volumes as they are.
3. Update the stack when idle. Reload FrostScope and check for **Screenshot service · v0.9.0** under **Settings → Workspace**. Open a site's preview and select **Refresh screenshot** for an immediate capture.

**New installations** can use [compose-browser.yaml](../compose-browser.yaml). To add screenshots to an existing dashboard, [back up the volume](maintenance.md#backups), update the dashboard, then copy the `frostscope-browser` service, the dashboard’s dependency and `frostscope-browser:/run/frostscope:ro` mount, and the browser volume declaration. Redeploy when idle.

**Offline Docker hosts** can use [portainer-browser.yaml](../portainer-browser.yaml) and the [release archives](https://github.com/2004lkw/FrostScope-LAN/releases/tag/v0.9.0) for their architecture. An existing installation only needs the new `FrostScope-browser-ARCH.tar.gz` container image imported before step 3. Keep `pull_policy: never` for offline use.

### Load the screenshot service from GitHub

Run this on the Linux Docker host to fetch the matching container image and check its checksum. It only loads the new image. Return to step 2 above to switch the running stack.

```sh
(
  set -eu
  arch=$(docker version --format '{{.Server.Arch}}')
  case "$arch" in amd64|arm64) ;; *) echo "Unsupported architecture $arch" >&2; exit 1 ;; esac
  work=$(mktemp -d)
  cd "$work"
  file="FrostScope-browser-$arch.tar.gz"
  release=https://github.com/2004lkw/FrostScope-LAN/releases/download/v0.9.0
  curl -fsSL "$release/SHA256SUMS" -o SHA256SUMS
  curl -fsSL "$release/$file" -o "$file"
  grep -F "  $file" SHA256SUMS | sha256sum -c -
  docker load -i "$file"
  rm -f "$file" SHA256SUMS
  cd ..
  rmdir "$work"
)
```

### What the preview shows

Each capture starts in a fresh, signed-out Chromium session. FrostScope follows up to eight redirects on the same IP through permitted web ports, including HTTP redirects, page refreshes and JavaScript navigation. It waits for the destination to render. If a redirect is blocked, loops or returns a blank page, the previous good image stays available for that site.

The isolated browser gets the page and permitted static files through the dashboard. It cannot use your cookies, enter credentials or submit forms. Sites that require external sign-in, session tokens, device API calls or external assets may look incomplete or have no preview.

With **Approve per site**, select **Capture screenshot** to allow the first capture. With automatic refresh enabled, the next view can refresh an older capture after a service upgrade.

**Auto-trust certificates** is off by default. For a self-signed login page on a trusted network, enable it under **Settings → Workspace → Website previews**, save settings, then refresh the screenshot. This skips certificate and hostname verification for all HTTPS screenshots, including redirects to HTTPS. It does not install a certificate or change discovery, add-on or updater connections. Leave it off when you need to verify the site's identity.

Automatic refresh runs every 24 hours for previously captured sites by default. Set **Refresh every (hours)** to 0 for manual refreshes. **Excerpts only** clears saved images. Turning previews off clears images and excerpts. Images share a 96 MiB limit and are included in database backups.

## Ping permission

The supplied stacks use an unprivileged [Linux ping socket](https://docs.kernel.org/networking/ip-sysctl.html#ip-variables). The container can run these checks without a `ping` command. A permission failure appears as **Unavailable**.

For an older stack, verify the container has its own [network namespace](https://docs.docker.com/reference/cli/docker/container/run/#sysctl). Only in that case, check for this setting under the `frostscope` service. Avoid applying it to host or shared networking.

```yaml
    sysctls:
      net.ipv4.ping_group_range: "10001 10001"
```

An in-app update cannot change container permissions. Keep the named volume and port, redeploy when idle, then refresh the results with a new scan.
