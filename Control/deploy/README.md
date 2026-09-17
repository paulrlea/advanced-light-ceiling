# Running the panel on the Potato

Two ways to run it at boot. **Kiosk** is what the Potato uses: it auto-logs in on the console and
starts the panel, and quitting the panel leaves you at a shell on the screen. The **systemd unit**
is the headless alternative. Install one, not both.

```
panel-kiosk.sh               runs the panel on the console, restarting it after a crash
bash_profile                 ~/.bash_profile: starts panel-kiosk.sh on tty1 (not over SSH)
autologin.conf               getty override: log roof in on tty1 without a password
panel-watchdog.sh            restarts a panel whose heartbeat has gone stale (a stuck panel)
panel-watchdog.service/.timer  run the watchdog every 30 s
lightceiling-panel.service   the systemd alternative to the kiosk
bin/panel-*.sh               the everyday scripts, linked into the home folder (below)
install-home-scripts.sh      (re)creates those links
```

## Scripts in the home folder

Installed on the Potato as links in `/home/roof`, pointing at `Control/deploy/bin/`, so they
update with the code. Reinstall them with `sh ~/LightCeiling/Control/deploy/install-home-scripts.sh`.

| Script | What it does |
|---|---|
| `~/panel-start.sh` | Start the panel on the screen, restarting it after a crash. `--once` runs it a single time, with no restart loop |
| `~/panel-stop.sh` | Stop it cleanly (the same as Esc). Forces it after 5 s if it's stuck |
| `~/panel-restart.sh` | Restart it, e.g. after updating the code. Under the kiosk it's back in ~3 s |
| `~/panel-status.sh` | Running or not, what started it, the link, heartbeat health, auto-login, watchdog, last log lines |
| `~/panel-logs.sh` | Watchdog restarts from today, then follow the panel's log (Ctrl+C to stop following) |
| `~/panel-link.sh teensy` / `sim [host]` / `none` | Choose what the panel controls; applies on the next start (`~/panel-restart.sh`) |
| `~/panel-autologin-on.sh` | Log in and start the panel at boot. Asks first, since the console then has a sudo shell |
| `~/panel-autologin-off.sh` | Back to a normal login prompt at boot |

All of them work over SSH as well as on the Potato's own keyboard. Started over SSH, the panel still
appears on the Potato's screen, but the keyboard input stays with the console.

**Stopping it:** hold pads **B5 + B6** together for 2 s on the controller; `Esc`, `Ctrl+C` or `Ctrl+Q` on the keyboard, `Ctrl+C` in the terminal that
started it, `~/panel-stop.sh`, or `kill <pid>`. All of these exit cleanly with code 0 and a
`panel exiting` line in the log, and the kiosk then drops to a shell instead of restarting. (Before
2026-09-16 Ctrl+C did nothing: Qt's event loop never let Python see the signal.)

The bare command underneath, for reference:

```bash
cd ~/LightCeiling && QT_QPA_PLATFORM=linuxfb ~/panelvenv/bin/python Control/panel/main.py --link teensy --fullscreen
```

## Kiosk install (done on the Potato 2026-09-16, except auto-login)

```bash
cd ~/LightCeiling/Control/deploy
cp bash_profile ~/.bash_profile
sudo install -m 755 panel-watchdog.sh /usr/local/bin/
sudo install -m 644 panel-watchdog.service panel-watchdog.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now panel-watchdog.timer
```

**Auto-login** is the last step, and deliberately a manual one: it means anyone at the Potato's
keyboard gets a shell as `roof`, who has passwordless sudo. Run `~/panel-autologin-on.sh` (it asks
first), then `sudo reboot`. `~/panel-autologin-off.sh` undoes it.

## What happens when

| Event | Result | Verified |
|---|---|---|
| Boot | tty1 logs in, `.bash_profile` starts the panel | after auto-login is installed |
| Panel crashes | Exit code ≠ 0: the kiosk restarts it after 3 s | 2026-09-16, `kill -KILL`: restarted |
| Panel quit on purpose | Exit code 0: you get a shell | 2026-09-16, SIGINT: `panel exiting: code 0` |
| Panel stuck (event loop stopped) | Heartbeat goes stale; the watchdog kills it within ~45 s and the kiosk restarts it | 2026-09-16, `kill -STOP`: restarted 50 s later |
| Teensy absent at boot | Status shows it waiting; connects when it appears | link code, not re-tested here |
| SSH login | Nothing starts (only tty1 launches the panel) | by the `.bash_profile` test |

## Why both a restart loop and a watchdog

A panel that **exits** and a panel that is **stuck** look identical on a framebuffer: `linuxfb`
leaves the last frame on the screen either way.

- **The restart loop** (or `Restart=always`) brings back a panel that exited or crashed.
- **The heartbeat** (`--heartbeat`) is touched from a Qt timer, which only fires while the event
  loop is running, so a stale file means the panel is wedged. The watchdog kills it, and the loop
  restarts it. It ignores a stale heartbeat when no panel is running, so quitting on purpose is
  left alone.
- **The pulse on screen** (top-left of the status strip) blinks from the same event loop. If it is
  not blinking, what you are looking at is a photograph, not a panel.

None of this affects the lights: effects and LED output run on the Teensy.

## Logs

```bash
tail -f ~/.local/state/lightceiling/panel.log          # kiosk: starts, links, controller, crashes
journalctl -t panel-watchdog --since today             # watchdog restarts
```

**One framebuffer, one panel.** Starting a second copy (for a screenshot, say) makes the two paint
over each other. Quit the running one first.

## The systemd alternative

```bash
sudo cp Control/deploy/lightceiling-panel.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now lightceiling-panel.service
```

It starts at boot with no login and restarts on any exit, including a deliberate one, and its log
is `/var/log/lightceiling/panel.log`. The watchdog handles it too.
