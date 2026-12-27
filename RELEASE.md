# FrostScope v0.10.0

Compatible screenshot updates now arrive with the signed dashboard update. **Settings → Updates** shows the active capture version and the installed Chromium image. Updates wait for screenshots, scans and add-ons to finish. A rollback restores the corresponding capture behavior on a compatible image.

### One-time setup for existing screenshot users

1. Update the dashboard through **Settings → Updates** and reload.
2. [Prepare the screenshot image](https://github.com/2004lkw/FrostScope-LAN/blob/v0.10.0/docs/installation.md#load-the-screenshot-service-from-github) and change only `frostscope-browser` to `ghcr.io/2004lkw/frostscope-lan:browser-0.10.0`. Keep the dashboard image, ports and volumes unchanged.
3. Update the stack when idle. Check for **Updates with dashboard** in Settings. Enable **Automatic updates** if you want compatible releases installed automatically.

Existing screenshot services keep working with their bundled behavior. Dashboard-only installations need no stack edit. The new host utility verifies the signed image manifest, chooses the Docker architecture and loads the image. Portainer still controls deployment for changes to Chromium or the base runtime.
