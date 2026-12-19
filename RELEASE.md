# FrostScope v0.6.0

## Rendered website previews

Hover over a local website or tap its eye button on a phone. Open the screenshot to enlarge it or refresh it from the details page. FrostScope keeps the last good capture when a website goes offline. **Settings → Workspace** offers per-site approval, an automatic refresh interval and an excerpts-only mode.

**Existing installations** can use **Settings → Updates → Check for updates → Update now**. A one-time Portainer change adds the optional browser. Back up your volume, keep your existing stack and follow the [screenshot setup](https://github.com/2004lkw/FrostScope-LAN#website-screenshots). The dashboard still works without Chromium.

The renderer uses a separate container with no network access. Login-only sites show their public sign-in page. Sites dependent on remote assets or authenticated API calls may render partially. Protect database backups, which include cached images.

**New installations** can use `compose-browser.yaml` or import both matching archives with `portainer-browser.yaml`. Standard Compose files still install the standalone dashboard. See [installation instructions](https://github.com/2004lkw/FrostScope-LAN#installation).
