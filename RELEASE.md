# FrostScope v0.4.0

## Manage servers inside Pi-hole Sync

- Enable **Settings → Plugins → Pi-hole Sync** and save. Open **Tools → Pi-hole Sync → Add server**. Add, test, edit or remove up to 16 Pi-hole v6 servers without editing Portainer.
- Choose **Password** or **No authentication** per server. No username is needed. Anonymous mode works when the server already allows it. FrostScope leaves the server's sign-in settings alone.
- **Test connection** checks DNS read access without changing records. **Fetch & compare** saves downloads. **Sync now** appears when two or more servers are configured and requires write access.
- Turning the plugin off hides it from Tools and blocks access to its page, API and downloads. Turning it on again restores the server list and saved DNS copies.

## Upgrade

Back up the database. When jobs finish, choose **Settings → Updates → Check for updates → Update now** and sign in after restart. Automatic updates can install while idle. The existing Docker image and stack can stay in place.

FrostScope reads any existing stack entries until you save or remove a server. That first edit moves the active list into the persistent volume. Keep a protected backup of the full volume, which holds both the encrypted list and its key. Database downloads exclude both files. HTTP connections send credentials unencrypted.

See the [Pi-hole Sync guide](https://github.com/2004lkw/FrostScope-LAN#pi-hole-sync) for setup, migration and write permissions. For a new installation, use the [Portainer guide](https://github.com/2004lkw/FrostScope-LAN#installation).
