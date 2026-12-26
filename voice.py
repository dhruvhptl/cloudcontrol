"""Interpret common remote requests and hand open-ended tasks to NOCA."""

import json
import os
import re
import subprocess
import uuid


PHRASES = {
    "play": "resume_video", "pause": "pause_video", "resume": "resume_video", "play pause": "play",
    "pause video": "pause_video", "pause the video": "pause_video", "resume the video": "resume_video",
    "play video": "resume_video", "play the video": "resume_video",
    "turn up the volume": "volume_up", "volume up": "volume_up",
    "turn down the volume": "volume_down", "volume down": "volume_down",
    "mute": "mute", "mute the volume": "mute", "unmute": "mute",
    "open youtube": "youtube", "go to youtube": "youtube", "youtube home": "youtube",
    "go back": "back", "scroll down": "down", "scroll up": "up",
    "go left": "left", "go right": "right", "select": "select", "press enter": "select",
    "next item": "tab", "exit fullscreen": "escape", "fullscreen": "fullscreen",
    "go fullscreen": "fullscreen", "skip forward": "forward", "rewind": "rewind",
    "skip forward 10 seconds": "forward", "rewind 10 seconds": "rewind",
}


def interpret(text):
    """Return a supported local command, or None for an agent task."""
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 500:
        raise ValueError("Enter a command between 1 and 500 characters.")
    text = text.strip().rstrip(".!?")
    text = re.sub(r"^please\s+", "", text, flags=re.IGNORECASE)
    phrase = re.sub(r"\s+", " ", text.lower())
    if phrase in PHRASES:
        return {"action": PHRASES[phrase]}
    websites = {"open browser": "https://www.google.com/", "open google": "https://www.google.com/",
                "open reddit": "https://www.reddit.com/", "open wikipedia": "https://www.wikipedia.org/"}
    if phrase in websites:
        return {"action": "open_url", "url": websites[phrase]}
    website = re.fullmatch(r"(?:open|go to|visit)\s+((?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?)", text, re.IGNORECASE)
    if website:
        return {"action": "open_url", "url": website.group(1)}
    search = re.fullmatch(r"(?:search(?: youtube)? for|search youtube|find on youtube)\s+(.+)", text, re.IGNORECASE)
    if search:
        return {"action": "search", "query": search.group(1).strip()}
    play = re.fullmatch(r"(?:play|put on|watch)\s+(.+?)(?:\s+on (?:youtube|the monitor|the tv|my monitor|my tv))*", text, re.IGNORECASE)
    if play and not re.search(r"\b(?:latest|newest|most recent)\b", play.group(1), re.IGNORECASE):
        return {"action": "play_video", "query": play.group(1).strip()}
    return None


class NocaAgent:
    """Launch tasks in an already-configured native NOCA sandbox."""

    def __init__(self, sandbox, distro=None):
        self.sandbox = sandbox
        self.command = ["noca"]
        if os.name == "nt":
            self.command = ["wsl.exe"]
            if distro:
                self.command += ["--distribution", distro]
            self.command += ["--exec", "noca"]
        self.task_id = None

    def invoke(self, verb, *args):
        result = subprocess.run(
            self.command + ["--output", "json", "task", verb, self.sandbox, *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        if result.returncode:
            raise RuntimeError("NOCA could not run the request. Verify the configured sandbox and model.")
        return json.loads(result.stdout)

    def start(self, text):
        if self.task_id:
            state = self.status().get("state")
            if state not in {"completed", "failed", "stopped"}:
                raise ValueError("A NOCA task is already active. Wait for it or stop it first.")
        task_id = f"cloudcontrol-{uuid.uuid4().hex}"
        self.task_id = task_id
        self.invoke("start", "--task-id", task_id, "--query", text)
        return {"state": "starting", "task_id": task_id}

    def status(self):
        if not self.task_id:
            return {"state": "idle"}
        result = self.invoke("status", "--task-id", self.task_id)
        state = result.get("state", result.get("status", "unknown"))
        state = {"succeeded": "completed", "planning": "starting", "awaiting_input": "awaiting_feedback"}.get(state, state)
        return {"state": state, "task_id": self.task_id}

    def stop(self):
        if self.task_id:
            self.invoke("stop", "--task-id", self.task_id)
        return self.status()


def configured_agent():
    sandbox = os.environ.get("NOCA_SANDBOX")
    if sandbox:
        return NocaAgent(sandbox, os.environ.get("NOCA_WSL_DISTRO"))
    return None
