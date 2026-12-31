# Contributing

[PRODUCT.md](docs/PRODUCT.md) says what it is for, [DESIGN.md](docs/DESIGN.md) how it looks, [AGENTS.md](AGENTS.md) which rules hold. The rules bind people and agents alike.

1. For anything larger than a repair, open an issue first and say what a person could do afterwards.
2. Install what [README.md](README.md) names. The tests start databases of their own; they need Postgres 17, `node`, and Chromium and WebKit from Playwright. They have run on macOS only.

       uv pip install --python .venv/bin/python -r test/requirements-test.txt && .venv/bin/python -m playwright install chromium webkit

   On macOS the browser tests use Playwright’s standalone Chromium headless shell to avoid repeatedly opening the desktop app. Chrome gets the account home and a separate temporary profile. Only a confirmed missing default keychain enables a mock keychain in disposable tests. Its test secret is shared, so keep test accounts and data synthetic. Report rendering never opts into this fallback.

3. `tools/check.sh quick` while you work, `tools/check.sh` before you send it; without Rex, Claude Code and Codex on your computer `quick` is enough. `.venv/bin/python test/trial.py` starts a copy with made-up work to try it by hand, on a phone's width too.
4. A new way in is entered in [capabilities.toml](server/capabilities.toml) first. Each commit that touches the product names what it touches, `Capability: talk`, or `Capability: none`.
5. No real reports, recordings, letters, addresses or keys, in no file, test or picture.

What you send in is under the [MIT licence](LICENSE), like the rest.
