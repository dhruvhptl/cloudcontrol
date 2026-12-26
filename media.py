"""Play YouTube videos in a dedicated Edge window on the selected display."""

import os
import tempfile
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


EDITABLE_FIELD = """submit => {
    if (!document.hasFocus()) return null;
    let element = document.activeElement;
    while (element?.shadowRoot?.activeElement) element = element.shadowRoot.activeElement;
    if (!element || element.matches(':disabled, [readonly], [aria-readonly="true"]')) return null;
    const textInput = element instanceof HTMLInputElement &&
        ['text', 'search', 'email', 'url', 'tel', 'number'].includes(element.type);
    if (!textInput && !(element instanceof HTMLTextAreaElement) && !element.isContentEditable) return null;
    const search = element.type === 'search' || element.enterKeyHint === 'search' ||
        element.closest('[role="search"], [role="searchbox"]');
    if (submit && search && element instanceof HTMLTextAreaElement && element.form) {
        element.form.requestSubmit();
        return 'submitted';
    }
    return search ? 'search' : 'text';
}"""


def youtube_url(query=None):
    if query:
        return "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
    return "https://www.youtube.com/"


class MediaPlayer:
    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="media")
        self.playwright = None
        self.context = None
        self.page = None
        self.display_id = None
        self.title = "Browser not opened yet"

    def navigate(self, display, query=None, play=False):
        return self.worker.submit(self._navigate, display, query, play).result()

    def control(self, action, display):
        return self.worker.submit(self._control, action, display).result()

    def open_page(self, display, url):
        return self.worker.submit(self._open_page, display, url).result()

    def field_after_click(self):
        return self.worker.submit(self._field_after_click).result()

    def current_field(self):
        return self.worker.submit(self._editable_field).result()

    def type_into_field(self, text, field):
        return self.worker.submit(self._type_into_field, text, field).result()

    def _field_after_click(self):
        if not self.page or self.page.is_closed():
            return None
        # Native mouse input is queued by Windows before the page processes the click.
        time.sleep(0.05)
        return self._editable_field()

    def _editable_field(self, submit=False):
        if not self.page or self.page.is_closed():
            return None
        from playwright.sync_api import Error

        for frame in self.page.frames:
            try:
                field = frame.evaluate(EDITABLE_FIELD, submit)
            except Error:
                # A click can navigate the page or detach an iframe.
                continue
            if field:
                return field
        return None

    def _type_into_field(self, text, field):
        if self._editable_field() != field:
            raise ValueError("The browser field lost focus. Click it again before sending text.")
        if text:
            self.page.keyboard.insert_text(text)
        if field == "search":
            result = self._editable_field(submit=True)
            if result == "search":
                self.page.keyboard.press("Enter")
            if result in ("search", "submitted"):
                return {"message": "Search sent to the browser."}
        return {"message": "Text sent to the browser."}

    def _open(self):
        if self.page and not self.page.is_closed():
            return self.page
        self._close()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise RuntimeError("Install Playwright on the laptop to use monitor playback.") from error
        profile_directory = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "CloudControl" / "media-browser"
        self.playwright = sync_playwright().start()
        try:
            self.context = self.playwright.chromium.launch_persistent_context(
                str(profile_directory), channel="msedge", headless=False, no_viewport=True,
                chromium_sandbox=True, accept_downloads=False,
                args=["--autoplay-policy=no-user-gesture-required", "--no-first-run"], timeout=20000,
            )
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        except Exception as error:
            self._close()
            raise RuntimeError("Edge could not open. Launch CloudControl from your signed-in Windows desktop and close any older CloudControl player.") from error
        return self.page

    def _place(self, page, display):
        if not display:
            raise RuntimeError("No Windows display was detected.")
        session = self.context.new_cdp_session(page)
        try:
            window_id = session.send("Browser.getWindowForTarget")["windowId"]
            session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "normal"}})
            session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {
                "left": display["left"] + 20, "top": display["top"] + 20,
                "width": max(400, display["width"] - 40), "height": max(300, display["height"] - 40),
            }})
            session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "maximized"}})
        finally:
            session.detach()
        page.bring_to_front()
        self.display_id = display["id"]

    def _navigate(self, display, query, play):
        if not display:
            raise RuntimeError("No Windows display was detected.")
        page = self._open()
        self._place(page, display)
        page.goto(youtube_url(query), wait_until="domcontentloaded", timeout=30000)
        self.title = page.title()
        if not play:
            return {"message": "YouTube opened on the selected display."}
        result = page.locator("ytd-video-renderer a#video-title[href*='/watch']").first
        try:
            result.wait_for(state="visible", timeout=18000)
        except Exception as error:
            raise RuntimeError("No playable search results appeared. Check the monitor for a YouTube consent or sign-in prompt.") from error
        title = (result.get_attribute("title") or result.inner_text()).strip()
        result.click(timeout=10000)
        page.wait_for_url("**/watch?**", timeout=18000)
        video = page.locator("video.html5-main-video").first
        video.wait_for(state="visible", timeout=18000)
        try:
            video.evaluate("video => video.play()")
        except Exception:
            page.locator("button.ytp-play-button").first.click(timeout=5000)
        page.wait_for_function("() => { const v = document.querySelector('video'); return v && !v.paused && v.readyState >= 2; }", timeout=15000)
        fullscreen = page.locator("button.ytp-fullscreen-button").first
        if not page.evaluate("Boolean(document.fullscreenElement)"):
            if fullscreen.is_visible():
                fullscreen.click(timeout=5000)
            else:
                page.keyboard.press("f")
        self.title = title
        return {"message": f"Playing: {title}"}

    def _open_page(self, display, url):
        if not display:
            raise RuntimeError("No Windows display was detected.")
        page = self._open()
        self._place(page, display)
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self.title = page.title()
        return {"message": f"Opened {self.title or url} on the selected display."}

    def _control(self, action, display):
        if not self.page or self.page.is_closed():
            return None
        page = self.page
        if display and self.display_id != display["id"]:
            self._place(page, display)
        if action in {"play", "pause_video", "resume_video", "rewind", "forward", "mute", "volume_up", "volume_down"}:
            if not page.locator("video").count():
                return None
            page.locator("video").first.evaluate("""(video, action) => {
                if (action === 'play') return video.paused ? video.play() : video.pause();
                if (action === 'pause_video') return video.pause();
                if (action === 'resume_video') return video.play();
                if (action === 'rewind') video.currentTime = Math.max(0, video.currentTime - 10);
                if (action === 'forward') video.currentTime = Math.min(video.duration || Infinity, video.currentTime + 10);
                if (action === 'mute') video.muted = !video.muted;
                if (action === 'volume_up') video.volume = Math.min(1, video.volume + 0.1);
                if (action === 'volume_down') video.volume = Math.max(0, video.volume - 0.1);
            }""", action)
            return {"message": "Playback updated."}
        keys = {"up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight",
                "select": "Enter", "tab": "Tab", "escape": "Escape", "fullscreen": "f"}
        if action == "back":
            page.go_back(wait_until="domcontentloaded", timeout=15000)
        elif action in keys:
            page.bring_to_front()
            page.keyboard.press(keys[action])
        else:
            return None
        self.title = page.title()
        return {"message": "Navigation sent to the monitor."}

    def _close(self):
        try:
            if self.context:
                self.context.close()
        finally:
            self.context = None
            self.page = None
            self.display_id = None
            self.title = "Browser closed"
            if self.playwright:
                self.playwright.stop()
                self.playwright = None

    def close(self):
        try:
            self.worker.submit(self._close).result()
        finally:
            self.worker.shutdown()
