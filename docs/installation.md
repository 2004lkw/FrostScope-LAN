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

Open the eye icon beside a website or open its details. Hover over a link to see the same preview. FrostScope labels each image with its source and time. When only text is available, it appears as a **Text excerpt**.

### Save a screenshot from a phone, tablet or computer

Use **Upload screenshot** to choose a PNG, JPEG or WebP image up to 20 MiB. Review it and choose **Save screenshot**. Everyone with dashboard access can see it, so crop out private details first. FrostScope saves a scaled copy and pauses automatic capture for this website. **Remove upload** restores the current capture settings. Uploads work in either stack with screenshots enabled.

### Automatic Chromium captures

- **New installation** — Use [compose-browser.yaml](../compose-browser.yaml) with registry access. For offline Portainer, import both `FrostScope-ARCH.tar.gz` and `FrostScope-browser-ARCH.tar.gz` for the host architecture and use [portainer-browser.yaml](../portainer-browser.yaml).
- **Adding the browser** — [Back up the volume](maintenance.md#backups) and install the dashboard update first. Import the browser archive for an offline stack. Copy the `frostscope-browser` service, the dashboard’s dependency and `frostscope-browser:/run/frostscope:ro` mount, and the browser volume declaration from the matching YAML. Keep the current dashboard image, stack name, data volume, settings and ports. Redeploy when idle.
- **Updating an existing browser** — The dashboard updater handles application files. To get the new page loading checks, open the existing stack in Portainer and change only the `frostscope-browser` image to `ghcr.io/2004lkw/frostscope-lan:browser-0.8.0`. For offline stacks, import the matching [v0.8.0 browser archive](https://github.com/2004lkw/FrostScope-LAN/releases/tag/v0.8.0) first. Update the stack when idle. Verify **Browser connected · v0.8.0** in **Settings → Workspace**.

**Capture on hover** renders eligible sites when viewed. With **Approve per site**, select **Capture screenshot** for each site. **Refresh screenshot** requests a new capture. A failed capture keeps the last successful image. The browser uses an anonymous session, so protected sites may show a sign-in screen. It runs in an isolated container and receives the saved page and permitted same-origin static files over a shared socket. Pages that require a signed-in session, external content or device API calls may need an upload.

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
