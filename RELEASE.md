# FrostScope v0.10.2

Fixed a screenshot service crash that could interrupt other previews in the queue. A page that requests more files while Chromium is closing can no longer write to the finished capture.

If a page stays blank after requesting blocked device API data, **Logs → Application** now identifies the issue. The log omits request URLs and data.

Install from **Settings → Updates** or leave automatic updates enabled. The existing `browser-0.10.0` image stays in place. If a scan or capture is running, FrostScope waits for it to finish.
