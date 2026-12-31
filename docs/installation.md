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

With **Automatic during scans**, FrostScope saves screenshots of eligible pages in the background as website checks finish. Hover over a website, select the eye icon or open its details to see the saved image and capture date. The count under **Settings → Workspace → Website previews** shows how many images are saved.

### Automatic Chromium captures

**Updating an existing service in Portainer**

1. Use **Settings → Updates → Update now**. Continue with these steps only if Settings reports a browser image change.
2. For an older service, [prepare its Docker image](#load-the-screenshot-service-from-github). In Portainer, edit the existing stack. Under `frostscope-browser` use `image: ghcr.io/2004lkw/frostscope-lan:browser-0.10.0` and `pull_policy: never` for a loaded image. Keep the dashboard image, ports, shared socket and data volume unchanged.
3. Update the stack when idle and leave image re-pulling off. Check the saved screenshot count in **Settings → Workspace** after a scan.

**New installations** can use [compose-browser.yaml](../compose-browser.yaml). To add screenshots to an existing dashboard, [back up the volume](maintenance.md#backups), update the dashboard, then copy the `frostscope-browser` service, the dashboard’s dependency and `frostscope-browser:/run/frostscope:ro` mount, and the browser volume declaration. Redeploy when idle.

**Offline Docker hosts** can use [portainer-browser.yaml](../portainer-browser.yaml) and the [release archives](https://github.com/2004lkw/FrostScope-LAN/releases/tag/v0.12.3) for their architecture. An existing installation only needs the new `FrostScope-browser-ARCH.tar.gz` container image imported before step 3. Keep `pull_policy: never` for offline use.

### Load the screenshot service from GitHub

If the host can pull from the GitHub registry, use `pull_policy: missing` and the image tag in step 2. Otherwise, run the following on the Docker host with Python 3.9+ and OpenSSL 3 or the Python `cryptography` package.

```sh
curl -fsSL https://github.com/2004lkw/FrostScope-LAN/releases/download/v0.12.3/frostscope_images.py -o frostscope_images.py
python3 frostscope_images.py 0.12.3 --apply
```

The [image loader](../tools/frostscope_images.py) detects AMD64 or ARM64, verifies the signed release manifest, checks the download, and loads the screenshot image directly into Docker. Continue with step 2 above to activate it. It never restarts containers or edits the stack.

Omit `--apply` to preview the tags. For a new installation, add `--load both` to prepare the dashboard as well. Use `--load app` for the dashboard alone. The loader supports releases starting with v0.10.0.

### What the preview shows

Each capture starts in a fresh, signed-out Chromium session. FrostScope follows up to eight redirects on the same IP through permitted web ports, including HTTP redirects, page refreshes and JavaScript navigation. It waits for the destination to render. If a redirect is blocked, loops or returns a blank page, the previous good image stays available for that site.

The isolated browser gets the page and permitted files through the dashboard. It can reuse static connections and versioned files during one capture. For recognized Portainer and UniFi OS login pages, FrostScope also permits a short list of anonymous startup reads on the same origin. Account and setup checks return only an HTTP status to Chromium. No cookies or credentials are forwarded and form submissions are blocked. Pages that depend on a session, external assets or other device APIs may still have incomplete or missing previews.

**Approve per site** requires **Capture screenshot** before the first image is saved. **Disable for this site** removes the saved image and stops further captures. An HTML error page such as a 404 can have a screenshot. API responses and browser authentication prompts do not. Open website details or **Logs → Application** for the reason a capture failed.

In automatic mode, a change to the capture code gives recently checked websites with a failed first image another attempt after the cooldown. Hovering over a website port in **Full Network** or device details shows the saved image immediately.

**Auto-trust certificates** is off by default. For a self-signed login page on a trusted network, enable it under **Settings → Workspace → Website previews**, save settings, then refresh the screenshot. This skips certificate and hostname verification for all HTTPS screenshots, including redirects to HTTPS. It does not install a certificate or change discovery, add-on or updater connections. Leave it off when you need to verify the site's identity.

By default, the next website check after 24 hours refreshes the image. Set **Refresh after (hours)** to 0 for manual refreshes. **Excerpts only** clears saved images. Turning previews off clears images and excerpts. Images share a 96 MiB limit and are included in database backups.

## Ping permission

The supplied stacks use an unprivileged [Linux ping socket](https://docs.kernel.org/networking/ip-sysctl.html#ip-variables). The container can run these checks without a `ping` command. A permission failure appears as **Unavailable**.

For an older stack, verify the container has its own [network namespace](https://docs.docker.com/reference/cli/docker/container/run/#sysctl). Only in that case, check for this setting under the `frostscope` service. Avoid applying it to host or shared networking.

```yaml
    sysctls:
      net.ipv4.ping_group_range: "10001 10001"
```

An in-app update cannot change container permissions. Keep the named volume and port, redeploy when idle, then refresh the results with a new scan.
