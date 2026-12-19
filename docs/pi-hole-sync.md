[FrostScope](../README.md) / [User guide](guide.md)

# Pi-hole Sync

Compare local **A**, **AAAA** and **CNAME** records across up to 16 [Pi-hole v6](https://docs.pi-hole.net/api/) servers. You can use the comparison table and download records with read-only access. A network scan never writes to DNS.

![Pi-hole Sync comparing local records on three sample servers, including missing and conflicting values](images/pi-hole.jpg)

## Connect a server

1. Enable **Settings → Plugins → Pi-hole Sync** and save. Open **Tools → Pi-hole Sync → Servers → Add server**.
2. Give the server a name and enter its private IPv4 address or URL. A bare IP uses HTTP. For HTTPS, enter the URL, such as `https://192.168.50.10:8443/admin/`. If the certificate is private, verify its SHA-256 fingerprint independently before entering it.
3. Choose **Password** for a [Pi-hole password or application password](https://docs.pi-hole.net/api/auth/). Pi-hole v6 has no username field. Choose **No authentication** only if the server already permits anonymous access. Saving this choice clears the stored password in FrostScope.
4. Select **Read only** to prevent writes to that server. Choose **Test connection** to verify read access, then **Save server**. Repeat for your other servers.

You can save an offline server. When editing a name, leave the password field blank to keep its value. Changing the server address or certificate fingerprint requires entering the password again.

## Compare and download records

Select **Fetch & compare**. Each column represents a server. Offline servers show the last saved records. Select **Conflict** to see competing values. The records also supply local names and aliases in [Full network](guide.md#full-network-and-network-map).

- **Export CSV** downloads the comparison table.
- **Backups & history** lets you download a server’s saved records as CSV or JSON. **Restore record** stages a saved entry for review.
- **Last seen** and **Seen by** show the latest successful ping, web response, service check or connected UniFi report. Select the time for details. A saved name or failed check never refreshes the timestamp.

Use the 7, 30 or 90 day filters to find older records. **Never seen in scope** and **Untracked or uncertain** separate unknown devices from ambiguous names, unresolved aliases, IPv6 records and addresses outside the configured network. Check for reassigned addresses before deleting a record.

## Review and commit changes

1. Under **Apply to**, choose the destination servers. All writable servers start selected.
2. Choose **Sync missing** for a two-way merge, or use **Add record**, **Edit**, **Delete** or **Delete selected**. **Import CSV** accepts `Name,Type,Value` columns or a server backup CSV. All of these actions create a draft.
3. Select **Review changes** and read the proposed edits for each server. Choose **Commit changes** within five minutes to apply them. Discarding the draft leaves all servers unchanged.
4. Check the results. FrostScope saves a backup before writing, checks for concurrent edits and verifies each destination. A partially successful commit can leave changes pending. Refresh the comparison and use **Review retry** to approve a retry.

Sync uses online sources and skips conflicting values, incompatible aliases and mismatched CNAME lifetimes. A and AAAA records can coexist. Editing a record preserves other names on the same hosts line. Deleting through FrostScope prevents a returning server from adding the record back during a merge. Explicitly add or restore it to release that hold. Deletions made directly in Pi-hole have no hold.

Drafts stay in the current tab. Reloading, signing out, changing the server list or disabling the add-on clears them. Avoid concurrent edits during a commit. Pi-hole may briefly restart DNS after a change.

### If reads work but writes fail

The connection test verifies reads. Writes require permission to change Pi-hole configuration. Check for Docker-managed settings and review Pi-hole’s [application password permissions](https://docs.pi-hole.net/ftldns/configfile/#app_sudo) before granting additional access.

## Credentials and backups

Use a trusted connection to FrostScope and HTTPS to Pi-hole where available. HTTP carries credentials in clear text. Protect the entire data volume. Anyone with both `/data/pihole-servers.enc` and `/data/pihole-servers.key` can recover the stored credentials. A [database backup](maintenance.md#backups) includes DNS snapshots and excludes both files.

If you previously defined servers in the stack, the first save or removal stores the resulting list in the volume. Verify that list before removing old environment variables. Future stack edits will no longer override it.

Disabling Pi-hole Sync hides its tools and blocks server actions and downloads. Re-enabling restores the saved list and backups. Removing a server here keeps the backups and leaves the Pi-hole itself unchanged.
