# Ping monitor for Fenn

Network latency with sparklines on your Fenn notch.

## What it does

- Wide tile: latency to your first host. It turns red and says `down` when it can't connect.
- Pill: a wifi-slash icon appears when every host is unreachable.
- Page: a card per host with the sparkline, average latency and packet loss over the last 60 samples.
- Samples every 3 seconds. Default hosts: `1.1.1.1:443` and `google.com:443`.

## Install

1. Copy this folder to `%APPDATA%\Fenn\plugins\ping\` so that `plugin.toml` and `main.py` sit directly inside it.
2. In Fenn, open **Settings** and turn on **Plugin dev mode**. The tile appears within a few seconds, with no restart. (Without dev mode, restart Fenn.)
3. New tiles are added after the built-in ones, possibly on the second page. Use the pencil in the grid to move or resize it.

Requires Fenn with plugin support.

## Requirements

Python 3.8+ on your PATH. No extra packages.

## Network and privacy

- Opens a short TCP connection to each host you list, and nothing else. No data is sent.
- It measures TCP connect time (default port 443), not ICMP, so numbers differ slightly from the `ping` command.

## Settings and data

- Add hosts on the page as `host` or `host:port` (up to 6). Remove with the x.
- Hosts are saved in `%APPDATA%\Fenn\plugin-data\ping\config.json`. History is kept in memory only.

## Limitations

- A host that blocks the port will show as down even if it's online. Pick a port it serves.

## Troubleshooting

- **Tile says "Stopped":** hover it to see the error and the last lines of the plugin's output.
- **Nothing happens:** make sure `python --version` works in a new PowerShell window. If it doesn't, install Python from python.org and tick "Add python.exe to PATH".
- **Full log:** The `.log` file in `%APPDATA%\Fenn\` has the plugin's errors.
- **Plugins are programs.** They run with the same rights as Fenn. Read the code (it is one short file) before installing any plugin.

## Credits and license

MIT. See `LICENSE`.

## Files

- `plugin.toml`: the plugin manifest.
- `main.py`: the whole plugin.
- `LICENSE`, `.gitignore`.
