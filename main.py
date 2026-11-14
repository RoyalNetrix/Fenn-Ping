"""Fenn ping monitor. Stdlib only. Measures TCP connect time (default port 443), not ICMP.
Network: connects to the hosts you list, nothing else."""
import json, os, re, socket, sys, threading, time

HISTORY, EVERY, MAX_TARGETS = 60, 3, 6
DATA = os.environ.get("FENN_DATA_DIR") or os.environ.get("NOOK_DATA_DIR") or "."   # NOOK_DATA_DIR is the older name
CFG_PATH = os.path.join(DATA, "config.json")
out_lock, state_lock = threading.Lock(), threading.Lock()
cfg = {"targets": ["1.1.1.1:443", "google.com:443"]}
samples = {}
page_open, tile_w, note = False, 104, ""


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


def save_cfg():
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except OSError as e:
        print("save failed:", e, file=sys.stderr)


def txt(text, **kw):
    return {"type": "text", "text": text, **kw}


def probe(target):
    host, _, port = target.partition(":")
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, int(port or 443)), timeout=2):
            pass
        return (time.perf_counter() - t0) * 1000
    except (OSError, ValueError):
        return None


def stats(s):
    vals = [v for v in s if v is not None]
    avg = sum(vals) / len(vals) if vals else None
    loss = 100 * (1 - len(vals) / len(s)) if s else 0
    return vals, avg, loss


def render(page=False):
    with state_lock:
        ts = list(cfg["targets"])
        data = {t: list(samples.get(t, [])) for t in ts}
    if not ts:
        send({"type": "tile", "view": txt("Open to add a host", size="small", color="dim")})
    else:
        s = data[ts[0]]
        last = s[-1] if s else None
        down = bool(s) and last is None
        label = "…" if not s else ("down" if down else f"{round(last)} ms")
        icon = "wifi-slash" if down else "wifi-high"
        color = "red" if down else "accent"
        if tile_w < 70:
            tile = {"type": "column", "align": "center", "justify": "center", "gap": 0, "children": [
                {"type": "icon", "icon": icon, "size": 20, "color": color}, txt(label, size="small", bold=True)]}
        else:
            tile = {"type": "row", "align": "center", "gap": 8, "children": [
                {"type": "icon", "icon": icon, "size": 24, "color": color},
                {"type": "column", "gap": 0, "children": [txt(ts[0].split(":")[0], size="small", color="dim"),
                                                          txt(label, size="title")]}]}
        send({"type": "tile", "view": tile})
    alldown = bool(ts) and all(data[t] and data[t][-1] is None for t in ts)
    send({"type": "badge", "badge": {"kind": "glyph", "icon": "wifi-slash"} if alldown else None})
    if not page:
        return
    cards = []
    for t in ts:
        s = data[t]
        vals, avg, loss = stats(s)
        last = s[-1] if s else None
        lab = "…" if not s else ("down" if last is None else f"{round(last)} ms")
        cards.append({"type": "card", "padding": 8, "gap": 4, "children": [
            {"type": "row", "align": "center", "gap": 8, "children": [
                txt(t, bold=True), {"type": "spacer"},
                txt(lab, bold=True, color="red" if s and last is None else "text"),
                {"type": "button", "id": "rm:" + t, "icon": "x", "tooltip": "Remove"}]},
            {"type": "sparkline", "values": [v or 0 for v in s], "max": max(100, round(max(vals) * 1.2)) if vals else 100,
             "width": 470, "height": 28},
            txt(f"avg {round(avg)} ms · loss {loss:.0f}%" if avg is not None else "no replies yet", size="small", color="dim")]})
    send({"type": "page", "view": {"type": "column", "gap": 8, "scroll": True, "children": [
        {"type": "input", "id": "add", "value": "", "hint": "Add host or host:port, press Enter", "width": 300},
        *([txt(note, size="small", color="red")] if note else []), *cards]}})


def sampler():
    while True:
        with state_lock:
            ts = list(cfg["targets"])
        res = {}
        ths = [threading.Thread(target=lambda t=t: res.__setitem__(t, probe(t))) for t in ts]
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        with state_lock:
            for t in ts:
                s = samples.setdefault(t, [])
                s.append(res.get(t))
                del s[:-HISTORY]
        render(page_open)
        time.sleep(EVERY)


def main():
    global page_open, tile_w, note
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    load_cfg()
    threading.Thread(target=sampler, daemon=True).start()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        t = msg.get("type")
        if t == "event":
            i, v = str(msg.get("id")), str(msg.get("value") or "").strip()
            if i == "add" and msg.get("kind") == "submit":
                if re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?", v) and len(cfg["targets"]) < MAX_TARGETS and v not in cfg["targets"]:
                    with state_lock:
                        cfg["targets"].append(v)
                    save_cfg()
                    note = ""
                else:
                    note = f"Use host or host:port (max {MAX_TARGETS} hosts)."
                render(True)
            elif i.startswith("rm:"):
                with state_lock:
                    if i[3:] in cfg["targets"]:
                        cfg["targets"].remove(i[3:])
                        samples.pop(i[3:], None)
                save_cfg()
                render(True)
        elif t == "page_open":
            page_open = True
            render(True)
        elif t == "page_close":
            page_open = False
        elif t == "layout" and msg.get("target") == "tile":
            tile_w = msg.get("width", tile_w)
            render(page_open)
        elif t == "shutdown":
            save_cfg()
            return


if __name__ == "__main__":
    main()
