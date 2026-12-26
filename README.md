# CloudControl

A small phone remote for a Windows laptop connected to a TV over HDMI. It works from Safari and Chrome on the same home network.

## Download and run on Windows

1. On the Windows laptop, download the ZIP and choose **Extract All**. If you already have the project folder, open it. [Download CloudControl](https://github.com/dhruvhptl/cloudcontrol/archive/refs/heads/main.zip).
2. Double-click **launch-cloudcontrol.cmd** in the extracted folder while signed in to your Windows desktop. Keep the window open. If Windows Firewall asks about network access, allow it on your private home network.
3. Connect your phone to the same private Wi-Fi. Scan the pairing QR shown on the laptop, or open the **Phone URL** printed in the launcher and enter the displayed pairing code.
4. To play video on a TV, connect it over HDMI and choose it under **Playback display** on your phone. Enter a YouTube search and tap **Play first result on monitor**.

The first launch needs internet access. Setup uses your existing Python 3.10+ or installs Python 3.13 through Windows Package Manager (WinGet). It creates a project-local `.venv`, installs the packages for QR pairing, Edge playback, and screen capture, and installs Microsoft Edge if it is missing. If the laptop has no WinGet or Python, install Python 3.10 or newer and select **Add Python to PATH**, then double-click the launcher again. [Download Python for Windows](https://www.python.org/downloads/windows/).

Run **setup-cloudcontrol.cmd** if you want to install the dependencies without starting the remote. On later launches, double-click **launch-cloudcontrol.cmd** again. It starts on port 8767 when available, so use the **Phone URL** printed for that session. Press **Ctrl+C** in the launcher window to stop CloudControl.

Edge uses a dedicated CloudControl browser profile. If YouTube displays a consent or sign-in prompt, handle it on the selected monitor, then repeat the command. Use the playback and volume controls to operate the video in that window.

### Run from PowerShell

Open PowerShell in the project folder and run `.\launch-cloudcontrol.cmd` for the same setup and startup. To start the basic remote with an existing Python 3.10+ installation, run `python server.py`. This uses port 8765 by default. For manual pairing, find the laptop's active network adapter IPv4 address with `ipconfig`, open `http://<laptop-ip>:8765` on the phone, and enter the pairing code printed by the server.

## Mouse and keyboard

Use the bottom buttons to switch between Trackpad, Keyboard, and Media. Slide one finger to move the Windows cursor and tap to click. Slide two fingers together to scroll or pinch to zoom. The left and right click buttons sit above the trackpad. **Find cursor** centers the pointer on the target display. With **Settings → Target display → Automatic**, CloudControl follows a newly attached display. Select the TV explicitly if you want to keep the cursor there.

Tap **Keyboard** to open the phone keyboard, or click a text field in the controlled browser to switch to the Keyboard view. Text appears on the computer as you type or dictate. Tap **Enter** or **Search** when you want to submit. On a local HTTP connection, tap the microphone to use the phone keyboard’s dictation. Run CloudControl in your signed-in Windows desktop session to use these controls.

Append `#preview` to the phone URL to try the layout without pairing or sending input. On Android, connect to the same private Wi-Fi and use the current `http://` address printed by the launcher. Chrome may show a connection warning because the default LAN server uses HTTP. If the page times out, check the network and Windows Firewall for the launched Python executable.

For scan-to-pair, optionally install QR support with `python -m pip install "qrcode[pil]"`, then start with `python server.py --qr <laptop-ip>`. Scan the QR displayed on the laptop with your phone camera. Pairing happens automatically.

Use your phone keyboard's dictation button to speak a command in the voice panel and tap Run command. Built-in requests include "Search for jazz music", "Open YouTube", "Volume up" and "Go back". The active window title shows which Windows application receives keyboard commands. Stop the server with Ctrl+C. This prototype is intended for a trusted private network. Keep the port off the public internet.

## AI-powered desktop control

Open the local AI model setup from the dedicated Edge window's pairing screen. You can also open CloudControl on the laptop at `http://localhost:<port>` using the port printed by the launcher, pair, then expand **Configure AI model on this laptop**. Screenshot-based tasks use Pillow, which the launcher installs. Choose either provider:

- **OpenRouter**: enter your own API key and a vision model ID. The default is `~google/gemini-flash-latest`. The key stays in server memory and is cleared on restart. Screenshot-based AI tasks send the primary display to OpenRouter and the selected model provider.
- **Local Ollama**: install and start Ollama, run `ollama pull qwen3-vl:2b`, and select the Local Ollama provider. The model endpoint is `http://127.0.0.1:11434/v1`. Model quality and speed depend on the laptop.

Try a task such as "Find the latest video from MKBHD." A model examines screenshots of the selected Windows display and issues individual mouse and keyboard actions. The phone shows task progress and a Stop button. The screen agent handles media and browsing tasks with a limit of 12 actions per request. It is experimental and still needs live model and desktop testing.

For unattended startup, supply `OPENROUTER_API_KEY` and optionally `CLOUDCONTROL_MODEL` in the server process environment. A local compatible endpoint can be selected with `CLOUDCONTROL_MODEL_URL`, `CLOUDCONTROL_MODEL`, and an optional `CLOUDCONTROL_MODEL_KEY`.

## Optional NVIDIA NOCA integration

NOCA's browser controller can handle search and navigation. This requires a running controller on the laptop, with its own trusted TLS certificate, bearer token and visible Chromium session. Follow NVIDIA's [controller deployment instructions](https://docs.nvidia.com/noca/docs/how-it-works/controllers/deployment) and [Windows target requirements](https://docs.nvidia.com/noca/docs/quickstart/requirements).

Before starting CloudControl, configure the controller URL (matching the certificate), token and CA certificate path in PowerShell:

```powershell
$env:NOCA_BROWSER_URL = 'https://localhost:8001'
$env:NOCA_BROWSER_TOKEN = '<controller token>'
$env:NOCA_BROWSER_CA = 'C:\path\to\ca.pem'
python server.py
```

CloudControl creates a browser session on the first navigation and reuses it for subsequent searches. The browser is controlled through NOCA's HTTPS API. Keyboard and system volume commands still use Windows input and require the intended application to have focus. Stop and restart CloudControl if the NOCA session is lost.

For full NOCA agent tasks, set up a native sandbox linked to the intended Windows desktop following NVIDIA's [Quickstart](https://docs.nvidia.com/noca/docs/quickstart). Configure an image-capable, tool-calling model using [NOCA inference routing](https://docs.nvidia.com/noca/docs/docs/inference). OpenRouter uses a local-type provider with base URL `https://openrouter.ai/api` and your OpenRouter credential; a local Ollama endpoint can also be configured. Set `NOCA_SANDBOX` to the linked sandbox name, optionally set `NOCA_WSL_DISTRO`, and start CloudControl. On Windows the server invokes NOCA through WSL, so it requires a working Windows/WSL setup and installed CLI. Native NOCA approvals and input requests are handled in the NOCA terminal or TUI. This integration has yet to be tested with a live NOCA installation.

## Next milestone

Test the agent and remote on the actual TV. Direct browser speech recognition requires a compatible secure context, with iPhone keyboard dictation available on the local HTTP remote. A dedicated physical remote can reuse the command API.

## Development checks

```powershell
python -m py_compile server.py voice.py screen_agent.py displays.py media.py pairing.py
node --check web/remote.js
```

The second command is optional and requires Node.js for JavaScript syntax checking.
