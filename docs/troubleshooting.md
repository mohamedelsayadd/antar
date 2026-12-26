# Troubleshooting

- `antar status` shows what is wrong and which command fixes it. Details are in `~/.antar/antar.log`.
- **"No posts recognised":** set LinkedIn's language to English.
- **LinkedIn shows a security check:** Antar stops for 24 hours. Open LinkedIn in your normal browser and finish the check there.
- **"Antar is busy" or "running a job" on the page:** another step or a run is not finished. A run takes at most 33 minutes; `antar status` says when it started.
- **A search hangs:** a query is stopped after 3 minutes and a run after 30, and the next run continues. The last lines of the log show the step that hung.
- **Going back to v0.1:** it does not know approvals and would send waiting emails. Reject them first.
- **The icon does nothing or is missing:** run `antar shortcut`, then `antar open`, and read the message. On Linux, a new icon may appear only after you sign in again.
- **The update did not work:** run the install line again. Details are in `~/.antar/update.log`.
- **The schedule does not start:** Antar prints a command that you can run every 15 minutes with any scheduler.
