"""The pages of the app: app.html and what it loads. The service gives them out itself; with `front` in the configuration they lie at any place that serves files, and speak to the service at `address`.
`musagetes front <folder>` writes that place, with a vercel.json that says the same headers. Both addresses must be under one domain (app.example.com, api.example.com), or the browser keeps the sign-in from the pages."""
import hashlib, json, re, shutil
from pathlib import Path
from config import HERE, config

KINDS = {"sw.js": "text/javascript", "backend.js": "text/javascript", "scenes.js": "text/javascript", "manifest.webmanifest": "application/manifest+json", "icon.png": "image/png"}
ASK = "以后要我决定的问题、要我看的方案和报告，都送到 Musagetes。安装说明在 {{SITE}}/skill.md，请照着装好。"          # what a person pastes to an agent
ALWAYS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Permissions-Policy": "microphone=(self), display-capture=(self), screen-wake-lock=(self)"}
def places():
    """Where the service is reached, and where the app is opened. The same unless `front` is named."""
    try: c = config()
    except RuntimeError: c = {}
    a = (c.get("address") or "").rstrip("/"); return a, (c.get("front") or a).rstrip("/")
def welcome():
    """What somebody takes to their first agent. The guide lies at `site`; without one there is the address alone."""
    a, _ = places(); at = (config().get("site") or "").rstrip("/") if a else ""
    return a and {"mcp": a + "/mcp", **({"skill": ASK.replace("{{SITE}}", at)} if at else {})}
def split(): a, f = places(); return bool(a) and a != f
def version(): return hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("app.html", "backend.js", "scenes.js"))).hexdigest()[:12]
def app():
    """app.html, and its rules for the browser."""
    v = {"VERSION": version(), "SERVICE": places()[0] if split() else ""}; there = v["SERVICE"] or "'self'"
    return re.sub("__([A-Z]+)__", lambda m: json.dumps(v[m[1]]).replace("<", "\\u003c"), (HERE / "app.html").read_text()), \
        f"default-src 'self' 'unsafe-inline'; img-src 'self' blob:; connect-src {there}; frame-src {there}; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
def empty(to):
    to = Path(to)
    if to.exists() and any(to.iterdir()) and not (to / "vercel.json").exists(): raise SystemExit(f"musagetes: {to} holds something else")
    to.mkdir(parents=True, exist_ok=True); return to
def site(to):
    """The page that says what this is, with the guide for agents: for the address people are told, `site` in the configuration."""
    a, f = places(); at = (config().get("site") or "").rstrip("/"); to = empty(to)
    if not a or not at: raise SystemExit("musagetes site: name `address` and `site`, where this page will lie, in the configuration file")
    for x in (HERE / "site").iterdir():
        if x.name in ("index.html", "skill.md", "llms.txt"): (to / x.name).write_text(x.read_text().replace("{{ASK}}", ASK).replace("{{SITE}}", at).replace("{{APP}}", f).replace("{{API}}", a))
        elif x.suffix in (".webp", ".woff2", ".txt"): shutil.copyfile(x, to / x.name)
    shutil.copyfile(HERE / "icon.png", to / "icon.png"); say = lambda k, **h: {"source": k, "headers": [{"key": n.replace("_", "-"), "value": v} for n, v in h.items()]}
    (to / "vercel.json").write_text(json.dumps({"headers": [say("/(.*)", X_Content_Type_Options="nosniff", Referrer_Policy="no-referrer", Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
        say("/skill.md", Content_Type="text/markdown; charset=utf-8", Access_Control_Allow_Origin="*"), say("/llms.txt", Content_Type="text/plain; charset=utf-8", Access_Control_Allow_Origin="*")]}, indent=2) + "\n")
    print(f"{to}: the page for {at}")
def write(to):
    a, f = places()
    if not split() or not all(re.match(r"https://[^/]+$|http://localhost(:\d+)?$", x) for x in (a, f)): raise SystemExit("musagetes front: name `address`, where the service is reached, and `front`, where the pages will lie, in the configuration file")
    to = empty(to); page, csp = app(); (to / "index.html").write_text(page)
    for k in KINDS: shutil.copyfile(HERE / k, to / k)
    (to / "vercel.json").write_text(json.dumps({"rewrites": [{"source": "/t/:id", "destination": "/index.html"}],
        "headers": [{"source": "/(.*)", "headers": [{"key": k, "value": v} for k, v in {**ALWAYS, "Content-Security-Policy": csp}.items()]}]}, indent=2) + "\n")
    print(f"{to}: the pages for {f}, which speak to {a}")
