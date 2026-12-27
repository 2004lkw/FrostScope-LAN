# FrostScope v0.9.0

FrostScope takes screenshots automatically when you hover over a website or open its preview. A fresh, signed-out Chromium session follows HTTP redirects, page refreshes and JavaScript navigation, then waits for the destination to render. That can show the actual login form instead of a splash screen. There is no screenshot upload step.

Redirects stay on the same IP and use permitted web ports. Blocked redirects, loops and blank pages leave the previous good capture in place. Certificate verification stays on by default. Sites that require an existing session or an external sign-in may have limited previews.

## Upgrade

1. Select **Settings → Updates → Check for updates → Update now** and reload the dashboard.
2. For redirect support, also [update the screenshot service](https://github.com/2004lkw/FrostScope-LAN/blob/v0.9.0/docs/installation.md#automatic-chromium-captures) to `ghcr.io/2004lkw/frostscope-lan:browser-0.9.0` in Portainer. Hosts without registry access can [load the image directly from GitHub](https://github.com/2004lkw/FrostScope-LAN/blob/v0.9.0/docs/installation.md#load-the-screenshot-service-from-github). Keep the dashboard image, ports and volumes unchanged.
3. Check **Settings → Workspace** for **Screenshot service · v0.9.0**. Open a preview to refresh an older capture or select **Refresh screenshot** to request a new one.
