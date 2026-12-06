# Ping monitor for Fenn

Network latency with sparklines on your Fenn notch.

## What it does

- Wide tile: latency to your first host. It turns red and says `down 2m` (with how long) when it can't connect, and orange when it stays above your alert level.
- Pill: a wifi-slash icon when every host is unreachable, and a pulse when your first host stays above the **Alert above** level (off by default; choose 100, 200, 300 or 500 ms) for three checks in a row.
- Page: a card per host with a sparkline, min, average, max, jitter and packet loss over the last 60 checks, and a one-word quality rating (Excellent, Good, Fair, Poor).
- **Star** on a host's card makes it the host shown on the tile.
- **Quick add** buttons for Cloudflare, Google, Quad9 and OpenDNS.
- **Pause** stops every check (so nothing is sent) until you press Resume.
- **Copy a summary** puts a plain-text report on your clipboard, handy for a support message.
- **Recent outages** lists the last five and how long each lasted, since the plugin started.
- Samples every 3 seconds. Default hosts: `1.1.1.1:443` and `google.com:443`.

Want less data? See [Fenn-PingSaver](https://github.com/RoyalNetrix/Fenn-PingSaver).

## Install

1. Copy this folder to `%APPDATA%\Fenn\plugins\ping\` so that `plugin.toml` and `main.py` sit directly inside it.
2. In Fenn, open **Settings** and turn on **Plugin dev mode**. The tile appears within a few seconds, with no restart. (Without dev mode, restart Fenn.)
3. New tiles are added after the built-in ones, possibly on the second page. Use the pencil in the grid to move or resize it.

Requires Fenn with plugin support.

## Requirements

Python 3.8+ (Fenn can set it up for you, or use your own). No extra packages.

## Network and privacy

- Opens a short TCP connection to each host you list, and nothing else. No data is sent.
- It measures TCP connect time (default port 443), not ICMP, so numbers differ slightly from the `ping` command.
- A closed port still answers, so a host with a closed port counts as reachable and its card says so. A firewall that silently drops the connection shows as down.

## Settings and data

- Add hosts on the page as `host` or `host:port` (up to 6). Remove with the x.
- Hosts and their order, the alert level and the paused state are saved in `%APPDATA%\Fenn\plugin-data\ping\config.json`. History is kept in memory only.

## Limitations

- A firewall that silently drops the connection shows the host as down even if it's online. Pick a port it serves, such as 443.
- The sparkline and outage list live in memory and start empty when the plugin restarts.
- The alert watches the host on the tile only.

## Troubleshooting

- **Tile says "Stopped":** hover it to see the error and the last lines of the plugin's output.
- **Nothing happens:** Fenn can set up Python for you. If that didn't work, make sure `python --version` works in a new PowerShell window, or install Python from python.org and tick "Add python.exe to PATH".
- **Full log:** the logs of the last ten Fenn runs are in `%APPDATA%\Fenn\logs`.
- **Plugins are programs.** They run with the same rights as Fenn. Read the code (it is one short file) before installing any plugin.

## Credits and license

MIT. See `LICENSE`.

## Files

- `plugin.toml`: the plugin manifest.
- `main.py`: the whole plugin.
- `LICENSE`, `.gitignore`.
