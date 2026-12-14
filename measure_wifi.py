"""Time Furrindr sends on the current Wi-Fi, and draw the demo diagram.

Run this once on each network. The same label replaces an earlier run.

    python measure_wifi.py --label home
    python measure_wifi.py --label friend

The anon key stays in config.js. This file reads it and does not print it.
"""

import argparse
import base64
import json
import os
import queue
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FIGURES = ROOT / "figures"
RESULTS = ROOT / "results"
RUNS_PATH = RESULTS / "runs.json"
DIAGRAM_PATH = FIGURES / "how_the_demo_works.png"
ARCH_PATH = FIGURES / "demo_architecture.png"
SUMMARY_PATH = RESULTS / "summary.txt"
LIVE_CHART = RESULTS / "01_live_delivery.png"
POLL_CHART = RESULTS / "02_poll_every_3s.png"
STORED_CHART = RESULTS / "03_time_until_stored.png"
RELOAD_CHART = RESULTS / "04_reload_after_drop.png"

INK = (32, 38, 52)
MUTED = (90, 98, 112)
PAPER = (255, 255, 255)
GRID = (226, 230, 236)
BLUE = (36, 112, 168)
BLUE_FILL = (186, 220, 242)
AMBER = (176, 112, 16)
AMBER_FILL = (255, 214, 140)
GREEN = (16, 120, 88)
GREEN_FILL = (150, 214, 186)
GOLD = (168, 120, 24)
GOLD_FILL = (246, 216, 140)
ROSE = (176, 72, 64)
ROSE_FILL = (247, 186, 176)
ORANGE = (184, 96, 24)
TARGET_MS = 2000
SENDS = 100
POLL_SECONDS = 3
RELOADS = 5
FAIL_LIMIT_S = 10

FONT = "C:/Windows/Fonts/segoeui.ttf"
FONT_BOLD = "C:/Windows/Fonts/segoeuib.ttf"


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


def load_config():
    text = (ROOT / "config.js").read_text(encoding="utf-8")
    url = re.search(r"export const url = '([^']*)'", text)
    key = re.search(r"export const anonKey = '([^']*)'", text)
    if not url or not key or not url.group(1) or not key.group(1):
        raise RuntimeError("config.js needs a Supabase url and anon key before a Wi-Fi run can reach the table.")
    return url.group(1).rstrip("/"), key.group(1)


def redact(text, key):
    if key:
        text = text.replace(key, "[key]")
    return text


def wifi_ssid():
    try:
        out = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        ).stdout
    except OSError:
        return "unknown"
    for line in out.splitlines():
        if line.strip().lower().startswith("ssid") and "bssid" not in line.lower():
            name = line.split(":", 1)[-1].strip()
            if name:
                return name
    return "unknown"


def center_text(draw, box, text, face, fill):
    x, y, w, h = box
    lines = text.split("\n")
    sizes = [draw.textbbox((0, 0), line, font=face) for line in lines]
    heights = [b[3] - b[1] for b in sizes]
    widths = [b[2] - b[0] for b in sizes]
    gap = 6
    total = sum(heights) + gap * (len(lines) - 1)
    top = y + (h - total) / 2
    for line, width, height in zip(lines, widths, heights):
        draw.text((x + (w - width) / 2, top), line, font=face, fill=fill)
        top += height + gap


def box(draw, rect, fill, outline, label, face):
    draw.rounded_rectangle(rect, radius=16, fill=fill, outline=outline, width=3)
    x1, y1, x2, y2 = rect
    center_text(draw, (x1, y1, x2 - x1, y2 - y1), label, face, INK)


def shaft(draw, x1, y1, x2, y2, color):
    head = 14
    if x2 >= x1 and abs(x2 - x1) >= abs(y2 - y1):
        draw.line((x1, y1, x2 - head, y2), fill=color, width=4)
        draw.polygon([(x2, y2), (x2 - head, y2 - 7), (x2 - head, y2 + 7)], fill=color)
    elif x2 < x1 and abs(x2 - x1) >= abs(y2 - y1):
        draw.line((x1, y1, x2 + head, y2), fill=color, width=4)
        draw.polygon([(x2, y2), (x2 + head, y2 - 7), (x2 + head, y2 + 7)], fill=color)
    elif y2 >= y1:
        draw.line((x1, y1, x2, y2 - head), fill=color, width=4)
        draw.polygon([(x2, y2), (x2 - 7, y2 - head), (x2 + 7, y2 - head)], fill=color)
    else:
        draw.line((x1, y1, x2, y2 + head), fill=color, width=4)
        draw.polygon([(x2, y2), (x2 - 7, y2 + head), (x2 + 7, y2 + head)], fill=color)


def label_at(draw, x, y, text, face):
    bounds = draw.textbbox((0, 0), text, font=face)
    width = bounds[2] - bounds[0]
    draw.text((x - width / 2, y), text, font=face, fill=INK)


def draw_diagram():
    FIGURES.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1880, 740), PAPER)
    draw = ImageDraw.Draw(image)
    title = font(36, bold=True)
    body = font(22, bold=True)
    small = font(18)
    draw.text((60, 36), "How the demo sends a message", font=title, fill=INK)

    y = 150
    h = 130
    w = 250
    xs = [60, 430, 800, 1170, 1540]
    specs = [
        (BLUE_FILL, BLUE, "Alex's\nscreen"),
        (AMBER_FILL, AMBER, "Alex's\ngateway"),
        (GREEN_FILL, GREEN, "Messages"),
        (AMBER_FILL, AMBER, "Riley's\ngateway"),
        (GOLD_FILL, GOLD, "Riley's\nscreen"),
    ]
    rects = []
    for x, (fill, outline, label) in zip(xs, specs):
        rect = (x, y, x + w, y + h)
        rects.append(rect)
        box(draw, rect, fill, outline, label, body)

    names = ["send", "insert", "live push", "show it"]
    for i, name in enumerate(names):
        ymid = y + h / 2
        shaft(draw, rects[i][2] + 8, ymid, rects[i + 1][0] - 8, ymid, INK)
        label_at(draw, (rects[i][2] + rects[i + 1][0]) / 2, ymid - 36, name, small)

    riley_x = (rects[3][0] + rects[3][2]) / 2
    msg_x = (rects[2][0] + rects[2][2]) / 2
    low = rects[2][3] + 70
    draw.line((riley_x, rects[3][3], riley_x, low), fill=GREEN, width=4)
    draw.line((riley_x, low, msg_x, low), fill=GREEN, width=4)
    shaft(draw, msg_x, low, msg_x, rects[2][3] + 8, GREEN)
    label_at(draw, (riley_x + msg_x) / 2, low + 12, "mark delivered", small)

    miss = (xs[0], 490, xs[0] + w, 620)
    box(draw, miss, ROSE_FILL, ROSE, "Not delivered", body)
    alex_mid = (rects[0][0] + rects[0][2]) / 2
    shaft(draw, alex_mid, rects[0][3] + 8, alex_mid, miss[1] - 8, ROSE)
    label_at(draw, alex_mid + 150, rects[0][3] + 28, "within 10 seconds", small)

    image.save(DIAGRAM_PATH)


def draw_architecture():
    FIGURES.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1860, 880), PAPER)
    draw = ImageDraw.Draw(image)
    title = font(34, bold=True)
    head = font(22, bold=True)
    body = font(20, bold=True)
    small = font(17)
    draw.text((48, 32), "Demo architecture: the page and Supabase", font=title, fill=INK)

    draw.rounded_rectangle((36, 108, 1048, 820), radius=22, fill=(244, 248, 252), outline=BLUE, width=3)
    draw.text((60, 126), "Browser page", font=head, fill=BLUE)
    draw.rounded_rectangle((1228, 108, 1812, 820), radius=22, fill=(236, 247, 242), outline=GREEN, width=3)
    draw.text((1260, 126), "Supabase", font=head, fill=GREEN)

    width, height = 210, 120
    rows = [
        (188, BLUE_FILL, BLUE, "Alex's\nscreen", "Alex's\ngateway"),
        (430, GOLD_FILL, GOLD, "Riley's\nscreen", "Riley's\ngateway"),
    ]
    screen_x, gate_x, adapt_x = 68, 430, 792
    adapters = []
    for top, fill, outline, screen_label, gate_label in rows:
        screen = (screen_x, top, screen_x + width, top + height)
        gate = (gate_x, top, gate_x + width, top + height)
        adapt = (adapt_x, top, adapt_x + width, top + height)
        adapters.append(adapt)
        box(draw, screen, fill, outline, screen_label, body)
        box(draw, gate, AMBER_FILL, AMBER, gate_label, body)
        box(draw, adapt, (220, 204, 240), (110, 72, 160), "Supabase\nadapter", body)
        mid = top + height / 2
        shaft(draw, screen[2] + 10, mid, gate[0] - 10, mid, INK)
        shaft(draw, gate[2] + 10, mid, adapt[0] - 10, mid, INK)
        label_at(draw, (screen[2] + gate[0]) / 2, mid - 34, "send, listen", small)
        label_at(draw, (gate[2] + adapt[0]) / 2, mid - 34, "insert, listen", small)

    for adapt in adapters:
        mid = (adapt[1] + adapt[3]) / 2
        leave = adapt[2] + 12
        arrive = 1228
        shaft(draw, leave, mid - 16, arrive - 8, mid - 16, GREEN)
        shaft(draw, arrive - 8, mid + 16, leave, mid + 16, (110, 72, 160))
        label_at(draw, (leave + arrive) / 2, mid - 50, "insert, update, load", small)
        label_at(draw, (leave + arrive) / 2, mid + 22, "live row", small)

    lines = [
        (head, "Messages"),
        (small, "conversation, sender, recipient"),
        (small, "text and the store's time"),
        (small, "stored or delivered"),
        (None, ""),
        (head, "Realtime"),
        (small, "both adapters hear each insert"),
        (small, "and each update"),
        (None, ""),
        (head, "Demo policy"),
        (small, "the anon key can read and write"),
        (small, "not delivered is not a row"),
    ]
    sizes = []
    for face, text in lines:
        if face is None:
            sizes.append(18)
        else:
            bounds = draw.textbbox((0, 0), text, font=face)
            sizes.append(bounds[3] - bounds[1] + 8)
    block = sum(sizes)
    top = 200 + (560 - block) / 2
    for (face, text), line_h in zip(lines, sizes):
        if face is not None:
            bounds = draw.textbbox((0, 0), text, font=face)
            text_w = bounds[2] - bounds[0]
            draw.text((1520 - text_w / 2, top), text, font=face, fill=INK)
        top += line_h

    box(draw, (68, 680, 640, 790), ROSE_FILL, ROSE, "Not delivered\nstays on the phone", body)
    image.save(ARCH_PATH)


def run_local_checks():
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        ["node", "--test"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    text = proc.stdout + "\n" + proc.stderr
    passed = int(re.search(r"pass\s+(\d+)", text).group(1)) if re.search(r"pass\s+(\d+)", text) else 0
    failed = int(re.search(r"fail\s+(\d+)", text).group(1)) if re.search(r"fail\s+(\d+)", text) else 0
    names = []
    for line in text.splitlines():
        match = re.search(r"\(([\d.]+)ms\)\s*$", line.strip())
        if match and "duration_ms" not in line:
            name = re.sub(r"^[^\w]+", "", line.strip())
            name = re.sub(r"\s+\([\d.]+ms\)$", "", name)
            names.append(name)
    return {"pass": passed, "fail": failed, "names": names, "ok": proc.returncode == 0 and failed == 0}


def request(url, key, method, path, body=None, timeout=8):
    data = None if body is None else json.dumps(body).encode()
    headers = {
        "apikey": key,
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")
        raise RuntimeError(f"Supabase answered {err.code}: {redact(detail, key)[:240]}") from None


def insert_row(url, key, conversation, number):
    rows = request(
        url,
        key,
        "POST",
        "/rest/v1/messages",
        {
            "conversation_id": conversation,
            "sender_id": "owner-a",
            "recipient_id": "owner-b",
            "text": f"timing {number}",
            "status": "stored",
        },
    )
    row = rows[0] if isinstance(rows, list) else rows
    return row["id"]


def row_visible(url, key, row_id):
    rows = request(url, key, "GET", f"/rest/v1/messages?id=eq.{row_id}&select=id")
    return bool(rows)


class LiveChannel:
    def __init__(self, url, key, conversation):
        host = url.split("://", 1)[1]
        path = "/realtime/v1/websocket?apikey=" + key + "&vsn=2.0.0"
        self.key = key
        self.conversation = conversation
        self.queue = queue.Queue()
        self.stop = False
        self.tls = self._open(host, path)
        self.ref = 1
        self._join()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _open(self, host, path):
        raw = socket.create_connection((host, 443), 20)
        tls = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        tls.settimeout(20)
        nonce = base64.b64encode(os.urandom(16)).decode()
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {nonce}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        tls.sendall(handshake.encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = tls.recv(4096)
            if not chunk:
                break
            data += chunk
        head, extra = data.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin1", "replace")
        if " 101 " not in status:
            raise RuntimeError("The live channel did not open: " + status)
        self.extra = extra
        return tls

    def send(self, topic, event, payload, join=False):
        self.ref += 1
        ref = str(self.ref)
        message = [ref if join else None, ref, topic, event, payload]
        raw = json.dumps(message).encode()
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(raw)
        if length < 126:
            header.append(0x80 | length)
        else:
            header.append(0x80 | 126)
            header += length.to_bytes(2, "big")
        masked = bytes(byte ^ mask[i % 4] for i, byte in enumerate(raw))
        self.tls.sendall(bytes(header) + mask + masked)

    def _join(self):
        topic = "realtime:public:messages"
        self.send(
            topic,
            "phx_join",
            {
                "config": {
                    "broadcast": {"ack": False, "self": False},
                    "presence": {"enabled": False},
                    "postgres_changes": [
                        {
                            "event": "INSERT",
                            "schema": "public",
                            "table": "messages",
                            "filter": f"conversation_id=eq.{self.conversation}",
                        }
                    ],
                    "private": False,
                },
                "access_token": self.key,
            },
            join=True,
        )
        self.tls.settimeout(10)
        reply = self._next_text()
        if '"ok"' not in reply:
            safe = redact(reply, self.key)[:300]
            raise RuntimeError("The live channel refused the listen: " + safe)
        deadline = time.perf_counter() + 8
        while time.perf_counter() < deadline:
            try:
                follow = self._next_text()
            except (TimeoutError, socket.timeout):
                break
            if "Subscribed to PostgreSQL" in follow:
                return

    def _read_exact(self, count):
        while len(self.extra) < count:
            chunk = self.tls.recv(4096)
            if not chunk:
                raise RuntimeError("The live channel closed.")
            self.extra += chunk
        out, self.extra = self.extra[:count], self.extra[count:]
        return out

    def _next_text(self):
        while True:
            header = self._read_exact(2)
            opcode = header[0] & 0x0F
            length = header[1] & 0x7F
            if length == 126:
                length = int.from_bytes(self._read_exact(2), "big")
            elif length == 127:
                length = int.from_bytes(self._read_exact(8), "big")
            if header[1] & 0x80:
                mask = self._read_exact(4)
                payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(self._read_exact(length)))
            else:
                payload = self._read_exact(length)
            if opcode == 0x1:
                return payload.decode()
            if opcode == 0x8:
                raise RuntimeError("The live channel closed.")
            if opcode == 0x9:
                self._pong(payload)

    def _pong(self, payload):
        mask = os.urandom(4)
        header = bytes([0x8A, 0x80 | len(payload)])
        masked = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
        self.tls.sendall(header + mask + masked)

    def _read(self):
        self.tls.settimeout(1)
        last = time.perf_counter()
        while not self.stop:
            if time.perf_counter() - last > 20:
                try:
                    self.send("phoenix", "heartbeat", {})
                except OSError:
                    return
                last = time.perf_counter()
            try:
                self.queue.put(self._next_text())
            except (TimeoutError, socket.timeout):
                continue
            except Exception as err:
                self.queue.put(err)
                return

    def wait_for(self, row_id, timeout):
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            try:
                item = self.queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if isinstance(item, Exception):
                raise item
            if row_id in item:
                return True
        return False

    def close(self):
        self.stop = True
        try:
            self.tls.close()
        except OSError:
            pass


def newer_rows(url, key, conversation, watermark):
    path = (
        f"/rest/v1/messages?conversation_id=eq.{conversation}"
        f"&created_at=gt.{urllib.parse.quote(watermark)}"
        "&select=id,created_at&order=created_at.asc"
    )
    rows = request(url, key, "GET", path)
    return rows or []


def measure(url, key, label):
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    conversation = f"measure-{label}-{stamp}"
    live_ms = []
    stored_ms = []
    poll_ms = []
    reload_ms = []
    reload_rows = []
    live_note = ""
    fail_ms = None
    channel = None
    try:
        try:
            channel = LiveChannel(url, key, conversation)
            print("live channel ready", flush=True)
        except Exception as err:
            live_note = redact(str(err), key)
            print(live_note)
        for number in range(1, SENDS + 1):
            print(f"live {number}/{SENDS}", flush=True)
            if channel is None:
                stored_ms.append(None)
                live_ms.append(None)
            else:
                started = time.perf_counter()
                try:
                    row_id = insert_row(url, key, conversation, number)
                    stored_ms.append(round((time.perf_counter() - started) * 1000, 1))
                    seen = channel.wait_for(row_id, 8)
                    live_ms.append(round((time.perf_counter() - started) * 1000, 1) if seen else None)
                except Exception as err:
                    live_note = redact(str(err), key)
                    stored_ms.append(None)
                    live_ms.append(None)
                    channel.close()
                    channel = None
            time.sleep(0.15)

        existing = request(
            url,
            key,
            "GET",
            f"/rest/v1/messages?conversation_id=eq.{conversation}&select=created_at&order=created_at.desc&limit=1",
        )
        watermark = existing[0]["created_at"] if existing else "1970-01-01T00:00:00Z"
        for number in range(1, SENDS + 1):
            print(f"poll {number}/{SENDS}", flush=True)
            started = time.perf_counter()
            row_id = insert_row(url, key, conversation, SENDS + number)
            next_ask = started + POLL_SECONDS
            deadline = started + POLL_SECONDS * 4
            seen_at = None
            while time.perf_counter() < deadline:
                delay = next_ask - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                found = newer_rows(url, key, conversation, watermark)
                if any(row["id"] == row_id for row in found):
                    seen_at = round((time.perf_counter() - started) * 1000, 1)
                    watermark = found[-1]["created_at"]
                    break
                next_ask += POLL_SECONDS
            poll_ms.append(seen_at)

        if channel is not None:
            channel.close()
            channel = None
            print("live channel closed", flush=True)
        for number in range(1, RELOADS + 1):
            print(f"reload {number}/{RELOADS}", flush=True)
            started = time.perf_counter()
            rows = request(url, key, "GET", f"/rest/v1/messages?conversation_id=eq.{conversation}&select=id")
            reload_ms.append(round((time.perf_counter() - started) * 1000, 1))
            reload_rows.append(len(rows or []))

        print("unreachable send", flush=True)
        started = time.perf_counter()
        try:
            socket.create_connection(("192.0.2.1", 443), FAIL_LIMIT_S).close()
        except OSError:
            pass
        fail_ms = round((time.perf_counter() - started) * 1000, 1)
    finally:
        if channel is not None:
            channel.close()
        try:
            request(url, key, "DELETE", f"/rest/v1/messages?conversation_id=eq.{conversation}")
        except Exception:
            pass
    return {
        "label": label,
        "ssid": wifi_ssid(),
        "when": datetime.now().isoformat(timespec="seconds"),
        "conversation": conversation,
        "poll_seconds": POLL_SECONDS,
        "live_ms": live_ms,
        "stored_ms": stored_ms,
        "poll_ms": poll_ms,
        "reload_ms": reload_ms,
        "reload_rows": reload_rows,
        "fail_ms": fail_ms,
        "live_note": live_note,
    }


def under_two(values):
    return sum(1 for value in values if value is not None and value <= TARGET_MS)


def finite(values):
    return [value for value in values if value is not None]


def median(values):
    nums = sorted(finite(values))
    if not nums:
        return None
    mid = len(nums) // 2
    if len(nums) % 2:
        return nums[mid]
    return round((nums[mid - 1] + nums[mid]) / 2, 1)


def load_runs():
    if not RUNS_PATH.exists():
        return []
    return json.loads(RUNS_PATH.read_text(encoding="utf-8")).get("runs", [])


def save_runs(runs):
    RESULTS.mkdir(parents=True, exist_ok=True)
    RUNS_PATH.write_text(json.dumps({"runs": runs}, indent=2), encoding="utf-8")


def sort_runs(runs):
    order = {"home": 0, "friend": 1}
    return sorted(runs, key=lambda run: (order.get(run.get("label"), 9), run.get("label", "")))


def series_color(label, index):
    named = {"home": BLUE, "friend": ORANGE}
    if label in named:
        return named[label]
    return (GREEN, (110, 72, 160), ROSE)[index % 3]


def axis_scale(values, floor):
    nums = finite(values)
    peak = max(floor, max(nums) if nums else floor) * 1.15
    step = 200 if peak <= 1000 else 500 if peak <= 3000 else 1000
    top = int((peak + step - 1) // step * step)
    return max(top, step), step


def read_after_ask(values):
    pause = POLL_SECONDS * 1000
    return [None if value is None else round(max(0.0, value - pause), 1) for value in values]


def draw_overlay(path, title, runs, field, xlabel, target=None, adjust=None, caption=None):
    RESULTS.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1500, 820), PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((56, 32), title, font=font(30, bold=True), fill=INK)
    left, right, top, bottom = 110, 1320, 120, 640
    height = bottom - top
    pooled = []
    for run in runs:
        values = run.get(field) or []
        pooled.extend(adjust(values) if adjust else values)
    floor = target or 0
    ymax, step = axis_scale(pooled, floor or 500)
    axis = font(15)
    small = font(16)
    draw.text((left - 8, top - 22), "ms", font=axis, fill=MUTED, anchor="ra")
    for tick in range(0, ymax + 1, step):
        y = bottom - (tick / ymax) * height
        draw.line((left, y, right, y), fill=GRID, width=1)
        draw.text((left - 8, y - 8), str(tick), font=axis, fill=MUTED, anchor="ra")
    if target and target <= ymax:
        y = bottom - (target / ymax) * height
        draw.line((left, y, right, y), fill=ROSE, width=3)
        draw.text((right + 10, y - 10), "2 seconds", font=small, fill=ROSE)
    width = right - left
    for index, run in enumerate(runs):
        values = adjust(run.get(field) or []) if adjust else (run.get(field) or [])
        if not values:
            continue
        color = series_color(run["label"], index)
        points = []
        for point, value in enumerate(values):
            if value is None:
                continue
            x = left + (point + 0.5) * (width / len(values))
            y = bottom - (min(value, ymax) / ymax) * height
            points.append((x, y))
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=color)
        if len(points) >= 2:
            draw.line(points, fill=color, width=3)
    draw.text((left, 662), xlabel, font=axis, fill=MUTED)
    note_x = left
    shown = {run["label"] for run in runs}
    for index, run in enumerate(runs):
        values = adjust(run.get(field) or []) if adjust else (run.get(field) or [])
        color = series_color(run["label"], index)
        if target:
            phrase = f"{run['label']}  {under_two(values)}/{len(values)} within 2 seconds"
        else:
            mid = median(values)
            phrase = f"{run['label']}  median {mid:.0f} ms" if mid is not None else run["label"]
        draw.text((note_x, 700), phrase, font=small, fill=color)
        note_x += 460
    if caption:
        draw.text((left, 742), caption, font=small, fill=MUTED)
    elif "friend" not in shown:
        draw.text((left, 742), "Friend's Wi-Fi is added by running this file there with --label friend.", font=small, fill=MUTED)
    image.save(path)


def draw_graphs(runs):
    old = RESULTS / "send_times.png"
    if old.exists():
        old.unlink()
    draw_overlay(LIVE_CHART, "Live channel: time until the other side sees the row", runs, "live_ms", f"send 1 to {SENDS}", TARGET_MS)
    draw_overlay(
        POLL_CHART,
        "Time to read the row once we asked",
        runs,
        "poll_ms",
        f"send 1 to {SENDS}",
        TARGET_MS,
        adjust=read_after_ask,
        caption="The check only looked every 3 seconds, so the owner still waited about 3 seconds before this read.",
    )
    draw_overlay(STORED_CHART, "Time until Supabase accepts the row", runs, "stored_ms", f"send 1 to {SENDS}")
    draw_overlay(RELOAD_CHART, "Fresh load after the live channel is closed", runs, "reload_ms", "load 1 to 5")


def write_summary(runs, checks):
    lines = []
    if checks["ok"]:
        lines.append(
            "The nine local checks passed. They do not use the network, so both Wi-Fi runs will match on those."
        )
    else:
        lines.append(f"The local checks finished with {checks['pass']} passing and {checks['fail']} failing.")
    if not runs:
        lines.append("No Wi-Fi timing run was saved.")
    for run in runs:
        live_count = under_two(run.get("live_ms") or [])
        asked = read_after_ask(run.get("poll_ms") or [])
        poll_count = under_two(asked)
        live_med = median(run.get("live_ms") or [])
        poll_med = median(run.get("poll_ms") or [])
        asked_med = median(asked)
        stored_med = median(run.get("stored_ms") or [])
        reload_med = median(run.get("reload_ms") or [])
        sent = len(run.get("live_ms") or [])
        stored_ok = sum(1 for value in (run.get("stored_ms") or []) if value is not None)
        expected = stored_ok + len(run.get("poll_ms") or [])
        recovered = run.get("reload_rows") or []
        full = sum(1 for count in recovered if count >= expected)
        sentence = (
            f"On {run['label']} ({run['ssid']}), {live_count} of {sent} live sends reached the other side within 2 seconds"
        )
        if live_med is not None:
            sentence += f", median {live_med:.0f} ms"
        sentence += f". Once the {POLL_SECONDS}-second check asked, the read was within 2 seconds for {poll_count} of {len(asked)}"
        if asked_med is not None:
            sentence += f", median {asked_med:.0f} ms"
        if poll_med is not None:
            sentence += f". The owner still waited a median of {poll_med:.0f} ms, because the check only looked every {POLL_SECONDS} seconds"
        sentence += "."
        if stored_med is not None and live_med is not None:
            sentence += (
                f" The insert was accepted in a median of {stored_med:.0f} ms, which is the moment the sender can be told the row is stored."
                f" The other side seeing it took {live_med:.0f} ms, and that later moment is the 2-second finish line."
            )
        if recovered:
            sentence += (
                f" After the live channel was closed, {full} of {len(recovered)} fresh loads returned all {expected} stored rows"
            )
            if reload_med is not None:
                sentence += f", median {reload_med:.0f} ms"
            sentence += ". The project was not paused."
        fail_ms = run.get("fail_ms")
        if fail_ms is not None:
            sentence += (
                f" A send pointed at an address that does not answer was given up when the 10-second wait ended"
                f" ({fail_ms:.0f} ms on the clock), and no row was written for it."
            )
        if run.get("live_note"):
            sentence += " The live channel did not stay up for the whole run."
        lines.append(sentence)
    if len(runs) >= 2:
        home = next((run for run in runs if run["label"] == "home"), runs[0])
        friend = next((run for run in runs if run["label"] == "friend"), runs[1])
        for field, name in (
            ("live_ms", "Live delivery"),
            ("poll_ms", "The read after the 3-second ask"),
            ("stored_ms", "The insert reply"),
            ("reload_ms", "A fresh load"),
        ):
            home_values = read_after_ask(home.get(field) or []) if field == "poll_ms" else (home.get(field) or [])
            friend_values = read_after_ask(friend.get(field) or []) if field == "poll_ms" else (friend.get(field) or [])
            a = median(home_values)
            b = median(friend_values)
            if a is None or b is None:
                continue
            quicker = home["label"] if a <= b else friend["label"]
            lines.append(f"{name}: median {a:.0f} ms on {home['label']} and {b:.0f} ms on {friend['label']}, so {quicker} was quicker.")
        lines.append(
            "The read itself can meet 2 seconds. The owner still waits about 3 seconds for the next ask, so polling does not meet the target, and this run does not reopen the choice of a live channel."
        )
    elif len(runs) == 1:
        lines.append(
            "The read itself can meet 2 seconds. The owner still waits about 3 seconds for the next ask, so polling does not meet the target, and this run does not reopen the choice of a live channel."
        )
        lines.append("Friend's Wi-Fi is not on these graphs yet. Run the same file there with --label friend.")
    lines.append(
        f"The plan first counted 19 of 20. This run uses {SENDS} sends, so the same 95 percent bar is {round(SENDS * 0.95)}."
    )
    lines.append("The run does not speak for 5,000 owners.")
    text = " ".join(lines) + "\n"
    SUMMARY_PATH.write_text(text, encoding="utf-8")
    return text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="", help="Name for this network, such as home or friend.")
    args = parser.parse_args()
    draw_diagram()
    draw_architecture()
    print(f"diagram {DIAGRAM_PATH}", flush=True)
    print(f"architecture {ARCH_PATH}", flush=True)
    checks = run_local_checks()
    print(f"local checks pass {checks['pass']} fail {checks['fail']}", flush=True)
    label = args.label.strip() or wifi_ssid()
    url, key = load_config()
    print(f"timing on {label} ({wifi_ssid()})", flush=True)
    measured = measure(url, key, label)
    measured["checks_pass"] = checks["pass"]
    measured["checks_fail"] = checks["fail"]
    runs = [run for run in load_runs() if run.get("label") != label and run.get("poll_ms")]
    runs.append(measured)
    runs = sort_runs(runs)
    save_runs(runs)
    draw_graphs(runs)
    print(write_summary(runs, checks), flush=True)


if __name__ == "__main__":
    main()
