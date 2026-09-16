# Running the panel on the Potato

Nothing here is installed yet; the panel has only been started by hand over SSH.

```
lightceiling-panel.service   systemd unit: starts the panel at boot, restarts it if it exits
panel-watchdog.sh            restarts the unit if the heartbeat goes stale (a stuck panel)
panel-watchdog.timer         runs the watchdog every 30 s
```

## Install

```bash
sudo cp Control/deploy/lightceiling-panel.service /etc/systemd/system/
sudo cp Control/deploy/panel-watchdog.{sh,timer} /usr/local/bin/ /etc/systemd/system/   # script, then timer
sudo chmod +x /usr/local/bin/panel-watchdog.sh
sudo systemctl daemon-reload
sudo systemctl enable --now lightceiling-panel.service panel-watchdog.timer
```

Check it with `systemctl status lightceiling-panel`, and read the panel's own log at
`/var/log/lightceiling/panel.log`.

## Why both a service and a watchdog

A panel that **exits** and a panel that is **stuck** look identical on a framebuffer: `linuxfb`
leaves the last frame on the screen either way. That already caused one "the panel stopped
responding" that turned out to be a process that was simply gone.

- **`Restart=always`** brings back a panel that exited or crashed.
- **The heartbeat** (`--heartbeat`) is touched from a Qt timer, which only fires while the event
  loop is running, so a stale file means the panel is wedged rather than gone. The watchdog
  restarts it.
- **The pulse on screen** (top-left of the status strip) blinks once a second from the same event
  loop. If it is not blinking, what you are looking at is a photograph, not a panel.

None of this affects the lights: effects and LED output run on the Teensy, which keeps going while
the panel restarts.

## Handy commands

```bash
systemctl restart lightceiling-panel          # after deploying new code
journalctl -u lightceiling-panel -n 50        # recent output
tail -f /var/log/lightceiling/panel.log       # lifecycle lines: links, controller, crashes
```

**One framebuffer, one panel.** Starting a second copy (for a screenshot, say) makes the two paint
over each other. Stop the service first.
