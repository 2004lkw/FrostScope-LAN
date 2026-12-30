# FrostScope v0.12.1

Hover over a website port in **Full Network** or in a device's details to see its saved screenshot. Select the image to enlarge it.

- Portainer and UniFi OS login pages can finish loading through a small set of anonymous startup requests. The isolated browser waits for visible controls before saving a login preview.
- Larger JavaScript bundles and additional static asset filenames are supported.
- Automatic capture retries recent missing screenshots when the capture code changes. A failed refresh preserves the last good image. Website details explain failures when no image is available.

Install from **Settings → Updates** or leave automatic updates enabled. Existing installations with the managed screenshot browser need no stack changes.
