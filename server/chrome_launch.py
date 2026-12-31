"""Environment for Chrome children. Importing this module must not change the caller."""
import json, os, shutil, subprocess, sys
from pathlib import Path


def environment(folder=None):
    env = os.environ.copy()
    if folder is not None:
        env["MAC_CHROMIUM_TMPDIR"] = str(folder)
    if sys.platform == "darwin":
        import pwd
        # The test runner can have a completely empty HOME. Its browser still
        # needs the account keychain, while --user-data-dir keeps the data apart.
        env["HOME"] = pwd.getpwuid(os.getuid()).pw_dir
        env.pop("CFFIXED_USER_HOME", None)
    return env


def test_switches(env):
    """Only for disposable test profiles. Never downgrade on an ambiguous failure."""
    if sys.platform != "darwin":
        return []
    result = subprocess.run(["/usr/bin/security", "default-keychain"],
                            env={**env, "LC_ALL": "C"}, capture_output=True, timeout=5)
    if result.returncode == 0 and result.stdout.strip():
        return []
    if result.returncode == 1 and not result.stdout.strip() and result.stderr.strip() == (
            b"security: SecKeychainCopyDefault: A default keychain could not be found."):
        return ["--use-mock-keychain"]
    raise RuntimeError("Cannot verify the default keychain for the temporary test browser")


def headless_shell(required=False):
    """Use the standalone shell installed by the project's Playwright on macOS, never the Dock app."""
    if sys.platform != "darwin":
        return None
    try:
        import playwright
        package = Path(playwright.__file__).parent / "driver" / "package"
        entries = json.loads((package / "browsers.json").read_text())["browsers"]
        revision = next(b["revision"] for b in entries if b["name"] == "chromium-headless-shell")
        configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        if configured == "0":
            root = package / ".local-browsers"
        elif configured:
            root = Path(configured)
        else:
            root = Path(environment()["HOME"]) / "Library/Caches/ms-playwright"
        for path in (root / f"chromium_headless_shell-{revision}").glob("*/chrome-headless-shell"):
            if shutil.which(str(path)):
                return str(path)
    except (ImportError, OSError, ValueError, TypeError, KeyError, StopIteration, AttributeError):
        # A partial or older Playwright installation must not break the CLI.
        if required:
            raise RuntimeError("Cannot locate Playwright's Chromium headless shell")
    if not required: return None
    raise RuntimeError("Install the test browser with .venv/bin/python -m playwright install chromium")


def test_driver(factory):
    """Keep even a killed test driver's profiles inside a directory owned by unittest."""
    import tempfile, unittest
    if sys.platform != "darwin":
        return factory().start()
    # Node chooses the profile directory before it applies the browser environment.
    folder = unittest.enterModuleContext(tempfile.TemporaryDirectory(dir="/tmp"))
    previous = os.environ.get("TMPDIR")
    os.environ["TMPDIR"] = folder
    try:
        return factory().start()
    finally:
        if previous is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = previous


def chromium_options():
    # Playwright otherwise supplies both switches even for sign-in tests.
    env = environment()
    ignored = ["--password-store=basic"]
    if not test_switches(env):
        ignored.append("--use-mock-keychain")
    return dict(env=env, ignore_default_args=ignored,
                args=["--disable-features=IsolateSandboxedIframes", "--autoplay-policy=no-user-gesture-required"])
