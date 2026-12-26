# Repository Guidelines

## Project Structure & Module Organization

`server.py` contains the HTTP server and Windows input handling. `voice.py` interprets requests and integrates the NOCA CLI. `screen_agent.py` implements the optional vision agent. `displays.py` enumerates monitors, and `media.py` manages targeted Edge playback. `web/` contains the phone interface. `README.md` describes installation and use.

## Build, Test, and Development Commands

Run `python server.py` with Python 3.10+ to start the remote on port 8765. Install Playwright for monitor playback and Pillow for the optional vision agent. Use `python -m py_compile server.py voice.py screen_agent.py displays.py media.py` and `node --check web/remote.js` for syntax checks.

## Coding Style & Naming Conventions

Follow the conventions of the chosen language and the surrounding code. Use descriptive names, consistent indentation, and small, focused modules. Apply the project's formatter and linter once configured. Keep unrelated formatting changes out of feature and bug-fix submissions.

## Testing Guidelines

The testing framework, file naming conventions, and coverage targets are pending project setup. Add appropriate tests when introducing behavior or fixing bugs. Include representative inputs and relevant error cases, and verify that existing tests continue to pass.

## Commit & Pull Request Guidelines

No Git history is currently available. Use concise, action-oriented commit subjects and keep commits focused. Pull requests should explain the change and its motivation, describe completed verification, link relevant issues when available, and include screenshots for visual changes.

## Security & Configuration

Keep credentials and secrets out of source control. Document required environment variables with safe example values and keep local configuration separate from shared project defaults.
