[FrostScope](../README.md) / [Installation](installation.md) / [User guide](guide.md)

# Updates and backups

## In-app updates

1. Open **Settings → Updates → Check for updates**.
2. Read the [release notes](https://github.com/2004lkw/FrostScope-LAN/releases/latest) and [back up your data](#backups).
3. When scans, screenshots and add-on operations are idle, select **Update now** for a compatible release. Sign in again after the restart.

**Automatic updates** saves immediately. It checks daily and installs compatible releases when idle. A successful manual check can also trigger installation while automatic updates are enabled. The check contacts GitHub’s public Releases API. GitHub can see the source address. FrostScope sends no inventory, account or DNS configuration with this request.

The Docker launcher verifies the signed application, version and runtime, then checks startup locally. If startup fails, it falls back to the previous version. After a successful install, **Roll back** returns to the previous application, keeps the current data and disables automatic installation.

### Screenshot updates

Starting with the [v0.10.0 screenshot image](installation.md#automatic-chromium-captures), **Update now**, automatic updates and rollback apply to compatible capture logic as well. The isolated screenshot service verifies the capture module separately for each distinct release. It uses the bundled capture if verification or compatibility checks fail. **Settings → Updates** shows the active capture version and the installed image. Updating dashboard features alone leaves cached images intact when the capture code is unchanged.

The service keeps its network isolation. Neither container needs a Docker socket, registry password or Portainer token. Older services continue to use their bundled behavior until the one-time image change. Chromium, Playwright or runtime changes can require a new image. Follow the image tag shown in Settings and use the [image loader](installation.md#load-the-screenshot-service-from-github) to prepare the files.

The app version can be newer than the image tag. Changes to the launcher, base runtime or dependencies require a new container image. In Portainer, import the matching archive for offline installs or pull the versioned registry image. Update the existing stack’s image tag and redeploy when idle. Keep the stack name, port and named volume.

### If an update fails

Check **Settings → Updates** and **Logs → Application** for the error and hostname.

- For DNS errors, check the container’s resolver and its upstream servers. Release metadata uses `api.github.com`. Downloads use `github.com` and GitHub’s asset hosts.
- For HTTPS errors, check outbound TCP 443, the system clock and certificate trust. Keep certificate and signature verification enabled.
- For release errors or rate limits, look for the HTTP status in the log.

After correcting the cause, select **Check for updates**. Automatic checks retry failed network requests after an hour.

## Backups

**Settings → Data → Backup database** downloads the SQLite database, including history, previews, notes, preferences and saved DNS records. Store it privately. For complete recovery, preserve the whole `/data` volume and the deployment configuration. The dashboard sign-in file and the credential files for [Pi-hole Sync](pi-hole-sync.md) and [UniFi Insights](unifi-insights.md) are separate from the database.

To restore a database, stop FrostScope and preserve the current volume. Copy the backup into a new empty data volume as `frostscope.sqlite3` with UID and GID 10001. Mount it at `/data` and start FrostScope. A CSV import restores discovery history only.

### Clear inventory and history

Back up the database first and wait for active operations to finish. Under **Settings → Data**, select **Clear inventory and history** and enter `CLEAR`.

This permanently removes websites, custom names, notes, favorites, previews, snapshots, service and ping results, scan runs, scanner logs and activity. It keeps settings, exclusions, application logs, dashboard sign-in and saved DNS backups. Interval schedules wait a full interval. Calendar schedules keep their dates.

For an administrator reset on redeployment, `FROSTSCOPE_CLEAR_INVENTORY_ONCE` accepts `CLEAR-` followed by a unique 32-character lowercase hexadecimal ID. This clears inventory at startup. A marker prevents the same ID from clearing the same database twice. Remove the variable after use and before restoring an earlier backup.

## Logs

Open **Logs** and choose **Combined**, **Application** or **Scanner**. Filter by level, message or scan number. Select a recent scan number to open the results. Paging back pauses live updates. **Refresh** returns to the latest entries. **Export CSV** downloads matching retained entries in UTC.

The dashboard retains up to 5,000 entries across both sources. Application entries cover startup, sign-ins, settings, DNS operations and updates. Scanner entries summarize progress, cancellations, interruptions and unavailable ping checks. For errors before the dashboard starts, use the container log in Portainer.

## Older installations

- **First upgrade from v0.1.0** — Back up the database and wait for active operations to finish. Import the new architecture-specific archive under **Images → Import**. Change only the image tag in the existing stack. Leave image re-pulling off, update the stack, sign in and confirm your settings.
- **Legacy password variable** — Starting with v0.2.1, the old `FROSTSCOPE_PASSWORD` initializes a saved hash once. Confirm you can sign in, then remove the variable from both the stack YAML and Portainer environment. Redeploy with the same volume and change the passphrase. Previous stack versions can retain the old value. A rollback to v0.2.0 needs its original password variable.

For local builds and testing, see [Development](development.md).
