# Contributing

[PRODUCT.md](PRODUCT.md) says what it is for, [DESIGN.md](DESIGN.md) how it looks, [AGENTS.md](AGENTS.md) which rules hold. The rules bind people and agents alike.

1. For anything larger than a repair, open an issue first and say what a person could do afterwards.
2. Install what [README.md](README.md) names. The tests start databases of their own; they need Postgres 17, `node`, and Chromium and WebKit from Playwright. They have run on macOS only.

       uv pip install --python .venv/bin/python -r requirements-test.txt && .venv/bin/python -m playwright install chromium webkit

3. `./check.sh quick` while you work, `./check.sh` before you send it. `.venv/bin/python trial.py` starts a copy with made-up work to try it by hand, on a phone's width too.
4. A new way in is entered in [capabilities.toml](capabilities.toml) first. Each commit that touches the product names what it touches, `Capability: talk`, or `Capability: none`.
5. No real reports, recordings, letters, addresses or keys, in no file, test or picture.

What you send in is under the [MIT licence](LICENSE), like the rest.
