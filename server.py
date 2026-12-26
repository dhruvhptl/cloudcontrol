"""CloudControl's local, pair-code protected Windows remote."""

import argparse
import base64
import ctypes
import html
import json
import os
import secrets
import socket
import ssl
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from voice import configured_agent, interpret
from screen_agent import ScreenAgent, configured_screen_agent
from displays import monitors, default_monitor
from media import MediaPlayer
from pairing import qr_assets, show_qr, terminal_qr


WEB = Path(__file__).resolve().parent / "web"
KEYS = {
    "up": (0x26,), "down": (0x28,), "left": (0x25,), "right": (0x27,),
    "select": (0x0D,), "back": (0x12, 0x25), "tab": (0x09,),
    "escape": (0x1B,), "play": (0xB3,), "volume_up": (0xAF,),
    "volume_down": (0xAE,), "mute": (0xAD,), "fullscreen": (0x46,),
    "rewind": (0x4A,), "forward": (0x4C,),
}
KEYBOARD_KEYS = {"enter": (0x0D,), "backspace": (0x08,), "tab": (0x09,),
                 "escape": (0x1B,), "address": (0x11, 0x4C),
                 **{key: KEYS[key] for key in ("up", "down", "left", "right")}}


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class InputData(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("data", InputData)]


def send_keys(keys):
    if os.name != "nt":
        raise RuntimeError("Keyboard controls require Windows.")
    send_inputs(key_events(keys))


def key_events(keys):
    events = []
    for key, released in [(key, False) for key in keys] + [
        (key, True) for key in reversed(keys)
    ]:
        flags = (2 if released else 0) | (1 if key in range(0x25, 0x29) or key >= 0xAD else 0)
        events.append(Input(1, InputData(keyboard=KeyboardInput(key, 0, flags, 0, 0))))
    return events


def send_inputs(events):
    inputs = (Input * len(events))(*events)
    send = ctypes.windll.user32.SendInput
    send.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
    send.restype = wintypes.UINT
    if send(len(inputs), inputs, ctypes.sizeof(Input)) != len(inputs):
        raise RuntimeError("Windows could not send input. Run CloudControl from your signed-in desktop.")


def send_text(text):
    if not isinstance(text, str) or not 0 < len(text) <= 300:
        raise ValueError("Enter between 1 and 300 characters.")
    send_inputs(text_events(text))


def text_events(text):
    encoded = text.encode("utf-16-le")
    events = []
    for index in range(0, len(encoded), 2):
        unit = int.from_bytes(encoded[index:index + 2], "little")
        for flags in (4, 6):
            events.append(Input(1, InputData(keyboard=KeyboardInput(0, unit, flags, 0, 0))))
    return events


def keyboard_target(expected):
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = wintypes.HWND
    target = foreground()
    if not target or (expected is not None and expected != target):
        raise ValueError("The focused window changed. Click the text field again.")
    return target


def edit_keyboard(body, player):
    erase, text = body.get("erase"), body.get("text")
    if type(erase) is not int or not 0 <= erase <= 300 or not isinstance(text, str) or len(text) > 300:
        raise ValueError("Invalid keyboard edit.")
    field = body.get("field")
    if field in ("text", "search") and (not player or player.current_field() != field):
        raise ValueError("The browser field lost focus. Click it again to continue typing.")
    target = keyboard_target(body.get("target"))
    events = key_events(KEYBOARD_KEYS["backspace"]) * erase + text_events(text)
    if events:
        send_inputs(events)
    return {"target": target}


def move_pointer(x, y):
    metrics = ctypes.windll.user32.GetSystemMetrics
    left, top, width, height = (metrics(index) for index in range(76, 80))
    if width <= 0 or height <= 0:
        raise RuntimeError("Windows could not read the display layout.")
    absolute_x = ((x - left) * 65536 + 32768) // width
    absolute_y = ((y - top) * 65536 + 32768) // height
    event = MouseInput(absolute_x, absolute_y, 0, 0xC001, 0, 0)
    send_inputs([Input(0, InputData(mouse=event))])


def trackpad(body, display):
    if not display:
        raise RuntimeError("No Windows display was detected.")
    dx, dy = body.get("dx", 0), body.get("dy", 0)
    click, wheel, zoom = body.get("click"), body.get("wheel", 0), body.get("zoom", 0)
    if (type(dx) is not int or abs(dx) > 1000 or type(dy) is not int or abs(dy) > 1000
            or click not in (None, "left", "right") or type(wheel) is not int or wheel not in (-1, 0, 1)
            or type(zoom) is not int or zoom not in (-1, 0, 1) or (wheel and zoom)):
        raise ValueError("Invalid trackpad input.")
    user32 = ctypes.windll.user32
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise RuntimeError("Could not read the Windows cursor.")
    left, top = display["left"], display["top"]
    right, bottom = left + display["width"], top + display["height"]
    x, y = point.x, point.y
    outside = not (left <= x < right and top <= y < bottom)
    if outside:
        if not (dx or dy or wheel or zoom):
            raise ValueError("Move the pointer on the trackpad first.")
        x, y = (left + right) // 2, (top + bottom) // 2
    if dx or dy or outside:
        move_pointer(min(max(x + dx, left), right - 1), min(max(y + dy, top), bottom - 1))
    if click:
        flags = (2, 4) if click == "left" else (8, 16)
        send_inputs([Input(0, InputData(mouse=MouseInput(0, 0, 0, flag, 0, 0))) for flag in flags])
    if wheel or zoom:
        scroll = Input(0, InputData(mouse=MouseInput(0, 0, ((wheel or zoom) * 120) & 0xFFFFFFFF, 0x800, 0, 0)))
        if zoom:
            down, up = key_events((0x11,))
            send_inputs([down, scroll, up])
        else:
            send_inputs([scroll])


def perform_screen_action(decision, bounds):
    action = decision.get("action")
    if action == "youtube":
        execute({"action": "youtube"}, None)
        return
    if action == "key":
        key = decision.get("key")
        shortcuts = {"enter": KEYS["select"], "address": (0x11, 0x4C), "select_all": (0x11, 0x41)}
        shortcuts.update({name: KEYS[name] for name in (
            "escape", "tab", "back", "up", "down", "left", "right", "fullscreen"
        )})
        if key not in shortcuts:
            raise ValueError("Unsupported key.")
        send_keys(shortcuts[key])
        return
    if action == "type":
        send_text(decision.get("text"))
        return
    if action == "scroll":
        direction = decision.get("direction")
        if direction not in ("up", "down"):
            raise ValueError("Invalid scroll direction.")
        left, top, right, bottom = bounds
        ctypes.windll.user32.SetCursorPos((left + right) // 2, (top + bottom) // 2)
        delta = 360 if direction == "up" else -360
        send_inputs([Input(0, InputData(mouse=MouseInput(0, 0, delta & 0xFFFFFFFF, 0x800, 0, 0)))])
        return
    if action == "click":
        x, y = decision.get("x"), decision.get("y")
        if type(x) not in (int, float) or type(y) not in (int, float) or not (0 <= x <= 1000 and 0 <= y <= 1000):
            raise ValueError("Invalid screen coordinates.")
        user32 = ctypes.windll.user32
        left, top, right, bottom = bounds
        if not any((m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]) == bounds for m in monitors()):
            raise RuntimeError("Display size changed.")
        px = left + round(x * (right - left - 1) / 1000)
        py = top + round(y * (bottom - top - 1) / 1000)
        if not user32.SetCursorPos(px, py):
            raise RuntimeError("Could not move the pointer.")
        send_inputs([Input(0, InputData(mouse=MouseInput(0, 0, 0, flags, 0, 0))) for flags in (2, 4)])
        return
    raise ValueError("Unsupported screen action.")


def active_window():
    if os.name != "nt":
        return "Desktop"
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowTextW.restype = ctypes.c_int
    text = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(user32.GetForegroundWindow(), text, len(text))
    return text.value or "Windows desktop"


def selected_display(server, available=None):
    if available is None:
        available = monitors()
    by_id = {display["id"]: display for display in available}
    with server.display_lock:
        attached = by_id.keys() - server.display_ids
        automatic = default_monitor([by_id[display_id] for display_id in attached])
        automatic = automatic or by_id.get(server.automatic_display_id) or default_monitor(available)
        server.display_ids = set(by_id)
        server.automatic_display_id = automatic["id"] if automatic else None
        return by_id.get(server.display_id) or automatic


def screen_action(server, decision, bounds):
    if decision.get("action") == "youtube":
        server.player.navigate(selected_display(server))
        return
    perform_screen_action(decision, bounds)


class NocaBrowser:
    def __init__(self, url, token, ca):
        if urllib.parse.urlparse(url).scheme != "https":
            raise ValueError("NOCA_BROWSER_URL must use HTTPS.")
        self.url = url.rstrip("/")
        self.token = token
        self.context = ssl.create_default_context(cafile=ca)
        self.session_id = None

    def post(self, path, body):
        request = urllib.request.Request(
            self.url + path, data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, context=self.context, timeout=30) as response:
            return json.load(response)

    def navigate(self, url):
        if self.session_id is None:
            self.session_id = self.post("/session/initiate", {})["session_id"]
        self.post("/navigation/go_to_url", {"session_id": self.session_id, "url": url})

    def close(self):
        if self.session_id:
            self.post("/session/cleanup", {"session_id": self.session_id})


def configured_browser():
    url = os.environ.get("NOCA_BROWSER_URL")
    if not url:
        return None
    return NocaBrowser(url, os.environ["NOCA_BROWSER_TOKEN"], os.environ["NOCA_BROWSER_CA"])


def execute(body, browser, agent=None, player=None, display=None):
    if not isinstance(body, dict):
        raise ValueError("Invalid command.")
    action = body.get("action")
    if action == "trackpad":
        trackpad(body, display)
        if body.get("click") == "left" and player:
            return {"field": player.field_after_click()}
        return None
    if action == "find_cursor":
        if not display:
            raise RuntimeError("No Windows display was detected.")
        move_pointer(display["left"] + display["width"] // 2, display["top"] + display["height"] // 2)
        return {"message": f"Cursor centered on {display['label']}."}
    if action == "keyboard_edit":
        return edit_keyboard(body, player)
    if action == "keyboard_submit":
        keyboard_target(body.get("target"))
        if body.get("field") == "search" and player:
            return player.type_into_field("", "search")
        send_keys(KEYBOARD_KEYS["enter"])
        return None
    if action == "keyboard_text":
        text = body.get("text")
        field = body.get("field")
        if field in ("text", "search") and player:
            if not isinstance(text, str) or not 0 < len(text) <= 300:
                raise ValueError("Enter between 1 and 300 characters.")
            return player.type_into_field(text, field)
        send_text(text)
        return {"message": "Text sent to the focused app."}
    if action == "keyboard_key":
        key = body.get("key")
        if not isinstance(key, str) or key not in KEYBOARD_KEYS:
            raise ValueError("Unsupported keyboard key.")
        send_keys(KEYBOARD_KEYS[key])
        return None
    if action == "open_url":
        url = body.get("url")
        if not isinstance(url, str) or not 0 < len(url.strip()) <= 1500:
            raise ValueError("Enter a website address.")
        url = url.strip()
        if "://" not in url:
            url = "https://" + url
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Enter an HTTP or HTTPS website address.")
        if not player:
            raise ValueError("The monitor browser is unavailable.")
        return player.open_page(display, url)
    if action == "voice":
        text = body.get("text")
        command = interpret(text)
        if command:
            result = execute(command, browser, agent, player, display)
            return result or {"message": "Remote command sent to Windows."}
        if not agent:
            raise ValueError("This request needs an AI model. Try a YouTube search or media command for now.")
        return {"task": agent.start(text.strip())}
    if action in ("agent_status", "agent_stop"):
        if not agent:
            raise ValueError("NOCA agent is not configured.")
        return {"task": agent.status() if action == "agent_status" else agent.stop()}
    if action in ("youtube", "search", "play_video"):
        url = "https://www.youtube.com/"
        query = None
        if action != "youtube":
            query = body.get("query")
            if not isinstance(query, str) or not query.strip() or len(query) > 300:
                raise ValueError("Enter a search between 1 and 300 characters.")
            url += "results?" + urllib.parse.urlencode({"search_query": query.strip()})
        if player:
            return player.navigate(display, query, play=action == "play_video")
        if action == "play_video":
            raise ValueError("The monitor player is not available.")
        if browser:
            browser.navigate(url)
        elif not webbrowser.open(url):
            raise RuntimeError("Could not open the browser.")
    elif isinstance(action, str) and (action in KEYS or action in ("pause_video", "resume_video")):
        if player:
            result = player.control(action, display)
            if result:
                return result
        if action in ("pause_video", "resume_video"):
            raise ValueError("Open a video using CloudControl first.")
        send_keys(KEYS[action])
    else:
        raise ValueError("Unknown command.")


class RemoteHandler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if getattr(self, "path", None) not in ("/api/status", "/favicon.ico") and not getattr(self, "quiet_input", False):
            super().log_request(code, size)

    def reply(self, status, body, content_type="application/json"):
        if content_type == "application/json":
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        auth = self.headers.get("Authorization", "")
        return secrets.compare_digest(auth.encode(), f"Bearer {self.server.pair_code}".encode())

    def local_client(self):
        address = self.client_address[0]
        return address == "127.0.0.1" or address == self.server.server_address[0]

    def selected_display(self):
        return selected_display(self.server)

    def configure_model(self, body):
        if not self.local_client():
            raise ValueError("Configure the model on the laptop itself.")
        if self.server.agent and self.server.agent.status().get("state") not in {"idle", "completed", "stopped", "failed"}:
            raise ValueError("Stop the current agent task before changing models.")
        model = body.get("model")
        if not isinstance(model, str) or not 0 < len(model.strip()) <= 160:
            raise ValueError("Enter a model ID.")
        if body.get("provider") == "openrouter":
            key = body.get("key")
            if not isinstance(key, str) or not key.startswith("sk-or-") or len(key) > 300:
                raise ValueError("Enter a valid OpenRouter API key.")
            self.server.agent = ScreenAgent("https://openrouter.ai/api/v1", model.strip(), key,
                                            lambda decision, bounds: screen_action(self.server, decision, bounds), self.selected_display)
        elif body.get("provider") == "local":
            self.server.agent = ScreenAgent("http://127.0.0.1:11434/v1", model.strip(), None,
                                            lambda decision, bounds: screen_action(self.server, decision, bounds), self.selected_display)
        else:
            raise ValueError("Select a supported model provider.")
        return {"message": "Model configured. Try a voice command from your phone."}

    def do_GET(self):
        files = {"/": ("index.html", "text/html; charset=utf-8"),
                 "/style.css": ("style.css", "text/css; charset=utf-8"),
                 "/remote.js": ("remote.js", "application/javascript; charset=utf-8")}
        if self.path in files:
            filename, content_type = files[self.path]
            self.reply(200, (WEB / filename).read_bytes(), content_type)
        elif self.path == "/display":
            if not self.local_client():
                self.reply(403, {"error": "Open the pairing screen on the laptop."})
                return
            page = (WEB / "display.html").read_text(encoding="utf-8")
            qr = ""
            if self.server.qr_data:
                qr = f'<div class="display-qr"><img src="data:image/png;base64,{self.server.qr_data}" alt="Scan to pair your phone"></div>'
            page = page.replace("{{QR_CONTENT}}", qr)
            page = page.replace("{{PHONE_URL}}", html.escape(self.server.phone_url))
            page = page.replace("{{PAIR_CODE}}", html.escape(self.server.pair_code))
            page = page.replace("{{SETUP_URL}}", html.escape(self.server.setup_url, quote=True))
            self.reply(200, page.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            if not self.authorized():
                self.reply(401, {"error": "Enter the pairing code shown on the laptop."})
                return
            available = monitors()
            display = selected_display(self.server, available)
            self.reply(200, {"connected": True, "noca": self.server.browser is not None,
                             "agent": self.server.agent is not None, "window": active_window(),
                             "agent_type": type(self.server.agent).__name__ if self.server.agent else None,
                             "browser_title": self.server.player.title,
                             "local": self.local_client(), "displays": available, "display": display,
                             "display_mode": "manual" if any(m["id"] == self.server.display_id for m in available) else "auto"})
        else:
            self.reply(404, {"error": "Not found."})

    def do_POST(self):
        if self.path != "/api/command":
            self.reply(404, {"error": "Not found."})
            return
        if not self.authorized():
            self.reply(401, {"error": "Pair your phone again."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 4096:
                raise ValueError("Invalid request.")
            body = json.loads(self.rfile.read(length))
            self.quiet_input = isinstance(body, dict) and body.get("action") == "trackpad"
            with self.server.command_lock:
                if isinstance(body, dict) and body.get("action") == "configure_model":
                    result = self.configure_model(body)
                elif isinstance(body, dict) and body.get("action") == "select_display":
                    if self.server.agent and self.server.agent.status().get("state") not in {"idle", "completed", "stopped", "failed"}:
                        raise ValueError("Stop the current AI task before changing displays.")
                    display_id = body.get("display_id")
                    available = monitors()
                    if display_id != "auto" and not any(display["id"] == display_id for display in available):
                        raise ValueError("The selected monitor is unavailable.")
                    self.server.display_id = None if display_id == "auto" else display_id
                    chosen = selected_display(self.server, available)
                    result = {"message": f"Controlling {chosen['label']}."} if chosen else None
                else:
                    result = execute(body, self.server.browser, self.server.agent, self.server.player, self.selected_display())
        except (ValueError, UnicodeError) as error:
            self.reply(400, {"error": str(error)})
        except RuntimeError as error:
            self.reply(502, {"error": str(error)})
        except Exception as error:
            print(f"Command failed: {type(error).__name__}")
            self.reply(502, {"error": "The laptop could not complete the command."})
        else:
            self.reply(200, {"ok": True, **(result or {})})


class CloudControlServer(ThreadingHTTPServer):
    def server_bind(self):
        if os.name == "nt":
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_server(host, port, desktop_setup):
    try:
        return CloudControlServer((host, port), RemoteHandler)
    except OSError as error:
        if not desktop_setup or port == 0 or (error.errno not in (48, 98, 10013, 10048)):
            raise
        server = CloudControlServer((host, 0), RemoteHandler)
        print(f"Port {port} is unavailable. Using port {server.server_port} for this session.", flush=True)
        return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--qr", metavar="LAN_IP", help="Show a pairing QR for this laptop's LAN address.")
    parser.add_argument("--desktop-setup", action="store_true", help="Open the local model setup and report desktop capture readiness.")
    args = parser.parse_args()
    if os.name == "nt":
        user32 = ctypes.windll.user32
        set_context = getattr(user32, "SetProcessDpiAwarenessContext", None)
        if set_context is None or not set_context(ctypes.c_void_p(-4)):
            user32.SetProcessDPIAware()
    browser = configured_browser()
    with open_server(args.host, args.port, args.desktop_setup) as server:
        server.pair_code = os.environ.get("CLOUDCONTROL_PAIR_CODE") or secrets.token_hex(5)
        server.command_lock = threading.Lock()
        server.browser = browser
        server.player = MediaPlayer()
        available = monitors()
        display = default_monitor(available)
        server.display_lock = threading.Lock()
        server.display_ids = {monitor["id"] for monitor in available}
        server.automatic_display_id = display["id"] if display else None
        server.display_id = None
        server.agent = configured_agent() or configured_screen_agent(
            lambda decision, bounds: screen_action(server, decision, bounds), lambda: selected_display(server))
        local_address = "127.0.0.1" if args.host == "0.0.0.0" else args.host
        server.setup_url = f"http://{local_address}:{server.server_port}/#pair={server.pair_code}&settings=1"
        server.phone_url = f"http://<laptop-ip>:{server.server_port}/"
        server.qr_data = None
        print(f"CloudControl | Port {server.server_port}\nPairing code: {server.pair_code}", flush=True)
        if args.qr or args.desktop_setup:
            try:
                address = args.qr or "auto"
                if address == "auto":
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                        route.connect(("192.0.2.1", 9))
                        address = route.getsockname()[0]
                server.phone_url = f"http://{address}:{server.server_port}/"
                link = f"{server.phone_url}#pair={server.pair_code}"
                png, matrix = qr_assets(link)
                server.qr_data = base64.b64encode(png).decode("ascii")
                if args.desktop_setup and sys.stdout.isatty():
                    print("\nScan this code with your iPhone camera:\n", flush=True)
                    print(terminal_qr(matrix), flush=True)
                elif not args.desktop_setup:
                    show_qr(link)
            except (RuntimeError, OSError) as error:
                print(f"QR unavailable: {error}", flush=True)
        print(f"Phone URL: {server.phone_url}", flush=True)
        if args.desktop_setup:
            try:
                from PIL import ImageGrab

                print(f"Screen capture ready: {ImageGrab.grab().size}", flush=True)
            except Exception as error:
                print(f"Screen capture unavailable: {type(error).__name__}. Run from your signed-in Windows desktop.", flush=True)
            display_url = f"http://{local_address}:{server.server_port}/display"
            print(f"Opening controlled browser on {display['label'] if display else 'Windows desktop'}…", flush=True)

            def open_display():
                try:
                    with server.command_lock:
                        server.player.open_page(selected_display(server), display_url)
                    print("Browser ready. Scan its QR or use the phone URL above.", flush=True)
                except Exception as error:
                    print(f"Controlled browser failed: {error}", flush=True)
                    webbrowser.open(display_url)

            threading.Thread(target=open_display, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.player.close()
            if browser:
                try:
                    browser.close()
                except Exception:
                    print("NOCA session cleanup failed.")


if __name__ == "__main__":
    main()
