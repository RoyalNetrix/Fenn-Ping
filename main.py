"""Fenn ping monitor. Stdlib only. Measures TCP connect time (default port 443), not ICMP.
Network: it connects to the hosts you list, and nothing else. No data is sent."""
import json, os, re, socket, sys, threading, time, traceback
from datetime import datetime

HISTORY, EVERY, IDLE_EVERY, MAX_TARGETS = 60, 3, 3, 6   # seconds; IDLE_EVERY is used while the page is closed
ALERTS = [0, 100, 200, 300, 500]                        # "alert above" choices in ms (0 = off)
PRESETS = [("Cloudflare", "1.1.1.1:443"), ("Google", "8.8.8.8:443"), ("Quad9", "9.9.9.9:443"), ("OpenDNS", "208.67.222.222:443")]

DATA = os.environ.get("FENN_DATA_DIR") or os.environ.get("NOOK_DATA_DIR") or "."   # NOOK_DATA_DIR is the older name
CFG_PATH = os.path.join(DATA, "config.json")
out_lock, state_lock = threading.Lock(), threading.Lock()
cfg = {"targets": ["1.1.1.1:443", "google.com:443"], "paused": False, "alert_ms": 0}
wake = threading.Event()   # wakes the sampler early (page opened, unpaused, host added)
samples, notes = {}, {}    # host -> last HISTORY results in ms (None = no reply); host -> why it failed
down_since, outages = {}, []   # host -> when it went down; finished outages (host, start, end), newest last
page_open, tile_w, note = False, 104, ""
page_sent = False   # Fenn can only open a page the plugin has sent, so the first render always sends one


def send(msg):
    with out_lock:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def load_cfg():
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    if cfg.get("alert_ms") not in ALERTS:
        cfg["alert_ms"] = 0


def save_cfg():
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except OSError as e:
        print("save failed:", e, file=sys.stderr)


def valid_host(h):
    """host or host:port: letters, digits, dots and hyphens, not starting or ending with a symbol, port 1-65535."""
    if not isinstance(h, str) or len(h) > 260:
        return False
    m = re.fullmatch(r"([A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?)(?::(\d{1,5}))?", h)
    return bool(m) and len(m.group(1)) <= 253 and (m.group(2) is None or 1 <= int(m.group(2)) <= 65535)


def txt(text, **kw):
    return {"type": "text", "text": text, **{k: v for k, v in kw.items() if v is not None}}


def probe(target):
    """(milliseconds or None, reason). A closed port still answers, so it counts as reachable."""
    host, _, port = target.partition(":")
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, int(port or 443)), timeout=2):
            pass
        return (time.perf_counter() - t0) * 1000, ""
    except ConnectionRefusedError:
        return (time.perf_counter() - t0) * 1000, "port closed (host answers)"
    except socket.gaierror:
        return None, "can't resolve the name (offline?)"
    except (OSError, ValueError):
        return None, "no reply"


def dur(sec):
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h {sec % 3600 // 60}m"


def stats(s):
    vals = [v for v in s if v is not None]
    if not s:
        return None
    jit = sum(abs(a - b) for a, b in zip(vals, vals[1:])) / (len(vals) - 1) if len(vals) > 1 else 0.0
    return {"min": min(vals) if vals else None, "avg": sum(vals) / len(vals) if vals else None,
            "max": max(vals) if vals else None, "jit": jit, "loss": 100 * (1 - len(vals) / len(s))}


def quality(st):
    if not st:
        return "Checking…"
    if st["avg"] is None:
        return "No replies"
    if st["loss"] >= 10:
        return "Poor"
    if st["avg"] < 30 and st["loss"] < 2:
        return "Excellent"
    if st["avg"] < 80 and st["loss"] < 5:
        return "Good"
    return "Fair" if st["avg"] < 150 else "Poor"


def slow(t):
    """True when the last 3 checks of a host were all at or above the alert level."""
    thr, s = cfg["alert_ms"], samples.get(t, [])[-3:]
    return bool(thr) and len(s) == 3 and all(v is not None and v >= thr for v in s)


def status(t):
    """(text, color, icon) for one host."""
    s = samples.get(t, [])
    if cfg["paused"]:
        return "Paused", None, "pause"
    if not s:
        return "…", None, "wifi-high"
    if s[-1] is None:
        return "down " + dur(time.time() - down_since.get(t, time.time())), "red", "wifi-slash"
    text = f"{round(s[-1])} ms"
    return (text, "orange", "wifi-low") if slow(t) else (text, None, "wifi-high")


def badge():
    ts = cfg["targets"]
    if cfg["paused"] or not ts:
        return None
    if all(samples.get(t) and samples[t][-1] is None for t in ts):
        return {"kind": "glyph", "icon": "wifi-slash"}
    return {"kind": "pulse"} if slow(ts[0]) else None


def report():
    lines = [f"Ping report, {datetime.now().strftime('%a %d %b %H:%M')}"]
    for t in cfg["targets"]:
        st = stats(samples.get(t, []))
        if not st or st["avg"] is None:
            lines.append(f"{t}: no replies" + (f" ({notes[t]})" if notes.get(t) else ""))
        else:
            lines.append(f"{t}: avg {st['avg']:.0f} ms, min {st['min']:.0f}, max {st['max']:.0f}, "
                         f"jitter {st['jit']:.0f} ms, loss {st['loss']:.0f}% ({quality(st)})")
    for t, a, b in outages[-5:]:
        lines.append(f"Outage: {t} down {dur(b - a)} at {datetime.fromtimestamp(a).strftime('%H:%M')}")
    return "\n".join(lines)


def host_card(t):
    s = samples.get(t, [])
    st = stats(s)
    text, color, _ = status(t)
    first = t == cfg["targets"][0]
    sub = ("On the tile · " if first else "") + quality(st) + (f" · {notes[t]}" if notes.get(t) else "")
    vals = [v for v in s if v is not None]
    head = [{"type": "column", "gap": 0, "children": [txt(t, bold=True), txt(sub, size="small", color="dim", wrap=True)]},
            {"type": "spacer"}, txt(text, bold=True, color=color)]
    if not first:
        head.append({"type": "button", "id": "primary:" + t, "icon": "star", "tooltip": "Show this host on the tile"})
    head.append({"type": "button", "id": "rm:" + t, "icon": "x", "tooltip": "Remove"})
    kids = [{"type": "row", "align": "center", "gap": 8, "children": head}]
    if s:
        kids.append({"type": "sparkline", "values": [v or 0 for v in s], "max": max(100, round(max(vals) * 1.2)) if vals else 100,
                     "width": 470, "height": 28})
    if st and st["avg"] is not None:
        kids.append(txt(f"min {st['min']:.0f} · avg {st['avg']:.0f} · max {st['max']:.0f} · jitter {st['jit']:.0f} ms · loss {st['loss']:.0f}%",
                        size="small", color="dim"))
    else:
        kids.append(txt("no replies yet" if not s else "no replies in the last %d checks" % len(s), size="small", color="dim"))
    return {"type": "card", "padding": 8, "gap": 4, "children": kids}


def render(page=False):
    global page_sent
    with state_lock:
        ts = list(cfg["targets"])
        if not ts:
            send({"type": "tile", "view": txt("Open to add a host", size="small", color="dim")})
        else:
            text, color, icon = status(ts[0])
            icon_color = color or "accent"
            if tile_w < 70:
                tile = {"type": "column", "align": "center", "justify": "center", "gap": 0, "children": [
                    {"type": "icon", "icon": icon, "size": 20, "color": icon_color}, txt(text, size="small", bold=True, color=color)]}
            else:
                tile = {"type": "row", "align": "center", "gap": 8, "children": [
                    {"type": "icon", "icon": icon, "size": 24, "color": icon_color},
                    {"type": "column", "gap": 0, "children": [txt(ts[0].split(":")[0], size="small", color="dim"),
                                                              txt(text, size="title", color=color)]}]}
            send({"type": "tile", "view": tile})
        send({"type": "badge", "badge": badge()})
        if not page and page_sent:
            return
        present = {t for t in ts}
        presets = [{"type": "button", "id": "preset:" + h, "label": n} for n, h in PRESETS if h not in present]
        cards = [host_card(t) for t in ts]
        recent = [txt(f"{t}: down {dur(b - a)} at {datetime.fromtimestamp(a).strftime('%H:%M')}", size="small", color="dim")
                  for t, a, b in outages[-5:][::-1]]
        alert = cfg["alert_ms"]
        view = {"type": "column", "gap": 8, "scroll": True, "children": [
            {"type": "row", "align": "center", "gap": 8, "children": [
                {"type": "input", "id": "add", "value": "", "hint": "Add host or host:port, press Enter", "width": 250},
                {"type": "spacer"},
                {"type": "button", "id": "pause", "label": "Resume" if cfg["paused"] else "Pause",
                 "icon": "play" if cfg["paused"] else "pause", "primary": bool(cfg["paused"])},
                {"type": "button", "id": "report", "icon": "copy", "tooltip": "Copy a summary"}]},
            *([{"type": "row", "align": "center", "gap": 6, "children": [txt("Quick add", size="small", color="dim"), *presets]}] if presets and len(ts) < MAX_TARGETS else []),
            {"type": "row", "align": "center", "gap": 8, "children": [
                txt("Alert above", size="small", color="dim"),
                {"type": "chips", "id": "alert", "options": ["Off"] + [f"{a} ms" for a in ALERTS[1:]], "selected": ALERTS.index(alert)}]},
            *([txt(note, size="small", color="red")] if note else []),
            *([txt("No hosts yet. Add one above, or use the defaults.", size="small", color="dim"),
               {"type": "button", "id": "defaults", "label": "Use defaults", "icon": "arrow-counter-clockwise", "primary": True}] if not ts else []),
            *([txt("Monitoring is paused. Nothing is being sent.", size="small", color="dim")] if cfg["paused"] else []),
            *cards,
            *([txt("Recent outages (since the plugin started)", size="small", color="dim"), *recent] if recent else [])]}
    send({"type": "page", "view": view})
    page_sent = True


def log_error(where):
    """Never let one bug stop the monitor: print the traceback (Fenn keeps it in its logs) and say so in Fenn."""
    traceback.print_exc()
    try:
        send({"type": "log", "level": "error", "message": f"ping: error in {where}: {sys.exc_info()[1]}"})
    except Exception:
        pass


def sampler():
    while True:
        try:
            sample_once()
        except Exception:
            log_error("sampler")
            time.sleep(5)


def sample_once():
    with state_lock:
        ts, paused = list(cfg["targets"]), cfg["paused"]
    if not paused:
        res = {}
        ths = [threading.Thread(target=lambda t=t: res.__setitem__(t, probe(t))) for t in ts]
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        now = time.time()
        with state_lock:
            for t in ts:
                if t not in cfg["targets"]:
                    continue
                ms, why = res.get(t, (None, "no reply"))
                s = samples.setdefault(t, [])
                s.append(ms)
                del s[:-HISTORY]
                notes[t] = why
                if ms is None and t not in down_since:
                    down_since[t] = now
                elif ms is not None and t in down_since:
                    outages.append((t, down_since.pop(t), now))
                    del outages[:-5]
        render(page_open)
        wake.wait(EVERY if page_open else IDLE_EVERY)
    else:
        wake.wait(60)
    wake.clear()


def add_host(h):
    global note
    h = h.strip()
    with state_lock:
        if h in cfg["targets"]:
            note = "That host is already in the list."
        elif len(cfg["targets"]) >= MAX_TARGETS:
            note = f"Up to {MAX_TARGETS} hosts. Remove one first."
        elif not valid_host(h):
            note = "Use host or host:port (port 1 to 65535)."
        else:
            cfg["targets"].append(h)
            note = ""
            save_cfg()
            wake.set()
    render(True)


def sanitize_cfg():
    """Settings files can be corrupted or hand-edited: keep only values of the right type and range."""
    cfg["targets"] = list(dict.fromkeys(h for h in cfg.get("targets", []) if valid_host(h)))[:MAX_TARGETS]
    cfg["paused"] = cfg.get("paused") is True
    if cfg.get("alert_ms") not in ALERTS:
        cfg["alert_ms"] = 0


def main():
    global page_open, tile_w, note
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    load_cfg()
    sanitize_cfg()
    render()   # a tile straight away, before the first checks finish
    threading.Thread(target=sampler, daemon=True).start()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            if handle(msg):
                return
        except Exception:
            log_error("message " + str(msg.get("type")))


def handle(msg):
    """Handles one message from Fenn. Returns True when it is time to quit."""
    global page_open, tile_w
    t = msg.get("type")
    if t == "event":
        i, v = str(msg.get("id")), msg.get("value")
        if i == "add" and msg.get("kind") == "submit":
            add_host(str(v or ""))
        elif i == "defaults":
            with state_lock:
                cfg["targets"] = ["1.1.1.1:443", "google.com:443"]
                save_cfg()
            wake.set()
            render(True)
        elif i.startswith("preset:"):
            add_host(i[7:])
        elif i.startswith("rm:"):
            with state_lock:
                if i[3:] in cfg["targets"]:
                    cfg["targets"].remove(i[3:])
                    for d in (samples, notes, down_since):
                        d.pop(i[3:], None)
                    save_cfg()
            render(True)
        elif i.startswith("primary:"):
            with state_lock:
                if i[8:] in cfg["targets"]:
                    cfg["targets"].remove(i[8:])
                    cfg["targets"].insert(0, i[8:])
                    save_cfg()
            render(True)
        elif i == "pause":
            cfg["paused"] = not cfg["paused"]
            save_cfg()
            wake.set()
            render(True)
        elif i == "alert" and isinstance(v, dict):
            cfg["alert_ms"] = ALERTS[max(0, min(len(ALERTS) - 1, int(v.get("index", 0))))]
            save_cfg()
            render(True)
        elif i == "report":
            send({"type": "copy", "text": report()})
    elif t == "page_open":
        page_open = True
        wake.set()
        render(True)
    elif t == "page_close":
        page_open = False
    elif t == "layout" and msg.get("target") == "tile":
        tile_w = msg.get("width", tile_w)
        render(page_open)
    elif t == "shutdown":
        save_cfg()
        return True
    return False


if __name__ == "__main__":
    main()
