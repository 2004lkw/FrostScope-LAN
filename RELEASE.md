# FrostScope v0.3.1

- **Logs** appears below Scan history. Switch between Combined, Application and Scanner, search for a message or scan number, filter by severity and export matching entries as CSV.
- **Scanner logs** track progress and results, including interrupted runs and unavailable ping checks. Select a recent scan number to open its results.
- **Application logs** record startup, sign-ins, settings changes, Pi-hole operations and updates. The dashboard retains up to 5,000 entries across both sources, starting with this release.
- **Update diagnostics** tell you which hostname failed and distinguish DNS, HTTPS, certificate, rate limit and download errors. Automatic checks retry network failures after an hour. Certificate and release signature verification remain enabled.

## Upgrade

Back up the database and allow any active jobs to finish. Use **Settings → Updates → Check for updates → Update now**. Versions 0.2.1 and 0.3.0 can install this signed application directly. If automatic updates are enabled, the application can install while idle. Sign in again after the restart. The Docker image version can stay at the earlier version.

For a new installation, follow the [Portainer guide](https://github.com/2004lkw/FrostScope-LAN#installation).
