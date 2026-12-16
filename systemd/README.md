# `systemd/`

Units that run the programs in `bin/`. The installer copies them to `/etc/systemd/system/`. The design is in `docs/PLAN.md` section 6.5.

| Unit | When it runs | What it does |
|---|---|---|
| `240mp-splash-redraw.service` | Early in every boot (`sysinit.target`), if the cmdline has `fullscreen_logo=1` | Keeps the splash on screen until 240-MP takes over, then blanks it (see `bin/README.md`) |
| `240mp-splash-sync.path` | When 240-MP saves `config.json` or `custom_color_schemes.json` | Starts `240mp-splash-sync.service` |
| `240mp-splash-sync.timer` | 90 s after boot | Starts `240mp-splash-sync-catchup.service`, as a catch-up in case a change was missed |
| `240mp-splash-sync.service` | When the path unit starts it | Runs `240mp-splash-sync` once, at idle CPU and disk priority, labelled `path` |
| `240mp-splash-sync-catchup.service` | When the timer starts it | The same, labelled `timer` |
| `240mp-splash-sync-shutdown.service` | At shutdown or reboot, after 240-MP has stopped | Runs `240mp-splash-sync` once more. At boot it does nothing |

**Why it's built this way:**
- **Template path unit.** `240mp-splash-sync.path.in` is a template: the installer replaces `@DATA_DIR@` with `data_dir` from `splash.conf`. systemd path units need a fixed path, so the data folder is worked out once, at install time (D19). The path can't contain spaces.
- **`PathChanged=`.** 240-MP rewrites `config.json` in place (truncate, then write), and `PathChanged=` fires when it closes the file. Every settings change triggers a sync, but the helper only writes `cmdline.txt` when the image changes.
- **No boot-time sync unit.** 240-MP's own unit is `After=multi-user.target`. So anything that `multi-user.target` waits for also delays 240-MP. A boot-time sync wanted by `multi-user.target` would hold 240-MP back for as long as Python takes to start. Hence the timer, plus a shutdown unit whose start is `/bin/true`.
- **Shutdown ordering.** Units stop in reverse start order. `Before=240mp.service` makes the shutdown sync stop after 240-MP, and `RequiresMountsFor=/boot/firmware /var/lib` makes it stop before those are unmounted. This covers 240-MP's Quit (its `ExecStopPost` runs `systemctl poweroff`) and `sudo reboot`. It also covers the Quit menu's Reboot (exit 12, then `systemctl reboot`), which is on 240-MP's `main` since 2026-10-16 but not yet released: v2026.09.14 only has Power Off and Exit to Terminal.
- **One service per trigger, each setting `SPLASH_TRIGGER`.** `--status` labels every sync with what started it (`path`, `timer`, `shutdown`, `install`, or `manual` from a shell). With one service shared by the path unit and the timer, systemd's `TRIGGER_UNIT` stayed at the timer's value, so later path-started runs were labelled `timer` (Pi 4, 2026-12-15). The helper no longer reads `TRIGGER_UNIT`.
- **Running at the same time.** The helper takes a lock, so overlapping runs (the path unit and the shutdown sync, say) take turns.
- **No start limit.** Stepping through themes saves `config.json` faster than systemd's default limit (5 starts in 10 s). Hitting it fails the service, and the path unit with it, which then stops watching. So both sync services set `StartLimitIntervalSec=0`.
- **Saves during a run.** If 240-MP saves while a sync is running, systemd folds that trigger into the current run. So the helper compares 240-MP's files before and after, and syncs again if they changed (up to 5 passes).

## Tests

`bin/tests/test_units.py` checks:
- the units point at programs that exist in `bin/`;
- the template fills in;
- the ordering rules above hold.

It also runs `systemd-analyze verify` when that's installed.

## Testing by hand on the Pi (before the installer exists)

This assumes the `bin/README.md` hand tests are in place: `candidate` applied, the programs and `splash.conf` in `/opt/240mp-splash/` and `/etc/240mp-splash/`.

1. Copy the five sync units (`240mp-splash-sync.service`, `.timer`, `.path.in`, `240mp-splash-sync-catchup.service` and `240mp-splash-sync-shutdown.service`) to the Pi. Then, in that folder (use the real `data_dir` if the 240-MP user isn't `pi`):
   ```
   sudo install -m 644 240mp-splash-sync.service 240mp-splash-sync.timer \
     240mp-splash-sync-catchup.service 240mp-splash-sync-shutdown.service /etc/systemd/system/
   sed 's|@DATA_DIR@|/home/pi/.local/share/240-MP|g' 240mp-splash-sync.path.in \
     | sudo tee /etc/systemd/system/240mp-splash-sync.path > /dev/null
   sudo systemctl daemon-reload
   sudo systemctl enable --now 240mp-splash-sync.path 240mp-splash-sync.timer \
     240mp-splash-sync-shutdown.service
   ```
2. **Path trigger (U6):**
   - Change the theme in 240-MP. Within a few seconds, `journalctl -u 240mp-splash-sync -n 5 --no-pager` should show "changed … -> …", and `cat /boot/firmware/cmdline.txt` should show the new image.
   - Change a setting that isn't the theme. Expect "already set".
   - Step quickly through several themes. The last one chosen should win.
3. **Shutdown sync** (a change the path unit misses):
   ```
   sudo systemctl stop 240mp-splash-sync.path
   ```
   Change the theme in 240-MP, then use **Quit** (power off). Power on again:
   - The splash should already be the new theme.
   - `/opt/240mp-splash/240mp-splash-sync --status` should list a sync at the shutdown time, "changed" and `[shutdown]`.
     - `--status` shows the last sync and the 10 before it, each with what started it: `shutdown`, `path`, `timer` or `manual`.
     - The timer adds an "unchanged" entry about 90 s after boot, so look in "Earlier syncs" too.
     - On Raspberry Pi OS the journal doesn't survive a reboot, so this list is the record.
   - Repeat with `sudo reboot` over SSH. Also try the Quit menu's **Reboot** on a 240-MP build that has it (newer than v2026.09.14).
   - Run `sudo systemctl start 240mp-splash-sync.path` afterwards (it's also back after any reboot).
4. **Catch-up timer:** about 90 s after boot, `journalctl -b -u 240mp-splash-sync-catchup --no-pager` should show one run, labelled `timer` in `--status`. A theme change after that should be labelled `path`. `systemctl list-timers 240mp-splash-sync.timer` shows when it ran.
5. **240-MP isn't delayed:** `systemd-analyze critical-chain 240mp.service` should list none of our units.
6. To undo:
   ```
   sudo systemctl disable --now 240mp-splash-sync.path 240mp-splash-sync.timer \
     240mp-splash-sync-shutdown.service
   sudo rm /etc/systemd/system/240mp-splash-sync{.service,.timer,.path,-catchup.service,-shutdown.service}
   sudo systemctl daemon-reload
   ```
   Disabling the shutdown unit with `--now` stops it, which runs one last sync. That's harmless.
