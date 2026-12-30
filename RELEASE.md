# FrostScope v0.12.2

**Full Network** now sorts every column. Select a heading to sort and select it again to reverse the order. On smaller screens, use **Sort by** and the arrow beside it.

- Sort all matching addresses together, including those beyond the first 100. Missing values stay at the bottom. The browser remembers your choice for live devices and saved views.
- **Last seen** starts with the most recent device. **Signal** starts with the strongest reading. When an IP has multiple entries in a column, the first available value sets the order and the entries stay together.
- **Export → Current view** keeps the selected order in CSV and HTML.

## Website previews

Hover over a website port in **Full Network** or in a device's details to see its saved screenshot. Select the image to enlarge it.

- Portainer and UniFi OS login pages can finish loading through a small set of anonymous startup requests. The isolated browser waits for visible controls before saving a login preview.
- Larger JavaScript bundles and additional static asset filenames are supported.
- Automatic capture retries recent missing screenshots when the capture code changes. A failed refresh preserves the last good image. Website details explain failures when no image is available.

Install from **Settings → Updates** or leave automatic updates enabled. Existing installations with the managed screenshot browser need no stack changes.
