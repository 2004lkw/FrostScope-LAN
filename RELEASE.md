# FrostScope v0.10.1

Website previews now show saved screenshots immediately. FrostScope takes the pictures in the background as it checks websites. Hovering or opening details never starts a capture.

- **Automatic during scans** replaces **Automatic on first view**. On scheduled installations, FrostScope also fills gaps for sites seen online in the past day. Per-site approvals, exclusions and disabled previews are respected.
- Check the saved image count in **Settings → Workspace**. The last good image stays visible if a refresh fails. Failure details are in **Logs → Application**.
- FrostScope can save HTML 400 and 404 pages with their original HTTP status. It skips non-page responses and authentication challenges.
- Websites and Services sit under Full network in the sidebar. The back arrow in website details returns to the original view and restores the map or list position.

Install from **Settings → Updates**. Keep the existing `browser-0.10.0` image if installed. [Screenshot setup](https://github.com/2004lkw/FrostScope-LAN/blob/v0.10.1/docs/installation.md#website-screenshots) is optional.
