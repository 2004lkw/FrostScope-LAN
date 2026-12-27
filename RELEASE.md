# FrostScope v0.8.0

Full network and Network map use icon-only expand and contract controls. The sidebar toggle is also icon-only. The header no longer labels the network.

## Website screenshots

- Fixed missing scripts, styles and login artwork on appliance pages. Chromium screenshots, uploaded images and text excerpts are clearly labeled.
- A failed or solid-color capture keeps the last good screenshot. You can also upload a screenshot from your own browser using the eye icon.
- **Auto-trust certificates** is off by default. To capture a trusted device with a self-signed certificate, enable it in **Settings → Workspace → Website previews** and save. It skips certificate and hostname checks for all HTTPS screenshot requests. Then choose **Refresh screenshot** on the website.

Install the dashboard through **Settings → Updates → Check for updates → Update now** and reload the tab. The changes above work with the existing browser helper.

The separate **browser-0.8.0** image waits for delayed login forms, fonts and artwork. For these new loading checks, [update the browser service in Portainer](https://github.com/2004lkw/FrostScope-LAN/blob/v0.8.0/docs/installation.md#automatic-chromium-captures). Keep the same dashboard image, volume and port.
