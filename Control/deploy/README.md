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
```

## Starting it by hand

```bash
~/LightCeiling/Control/deploy/panel-kiosk.sh
```

on the Potato's own keyboard and screen. Over SSH that paints the screen too, but the keyboard
stays with the console. The bare command, without the restart loop, is:

```bash
cd ~/LightCeiling && QT_QPA_PLATFORM=linuxfb ~/panelvenv/bin/python Control/panel/main.py --link teensy --fullscreen
```

**Stopping it:** `Esc`, `Ctrl+C` or `Ctrl+Q` on the keyboard, `Ctrl+C` in the terminal that
started it, or `kill <pid>`. All of these exit cleanly with code 0 and a `panel exiting` line in the
log, and the kiosk then drops to a shell instead of restarting. (Before 2026-09-16 Ctrl+C did
nothing: Qt's event loop never let Python see the signal.)

**Choosing the link:** the kiosk defaults to `--link teensy`, which waits for the Teensy and
connects whenever it appears. To drive the simulator on the PC instead:

```bash
mkdir -p ~/.config/lightceiling
echo 'PANEL_ARGS="--link sim --host 192.168.1.164"' > ~/.config/lightceiling/panel.env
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
keyboard gets a shell as `roof`, who has passwordless sudo.

```bash
sudo install -D -m 644 ~/LightCeiling/Control/deploy/autologin.conf /etc/systemd/system/getty@tty1.service.d/autologin.conf
sudo systemctl daemon-reload && sudo reboot
```

To undo it: `sudo rm -r /etc/systemd/system/getty@tty1.service.d && sudo systemctl daemon-reload`.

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
