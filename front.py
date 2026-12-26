"""The pages of the app: app.html and what it loads. The service gives them out itself; with `front` in the configuration they lie at any place that serves files, and speak to the service at `address`.
`musagetes front <folder>` writes that place, with a vercel.json that says the same headers. Both addresses must be under one domain (app.example.com, api.example.com), or the browser keeps the sign-in from the pages."""
import hashlib, html, json, re, shutil
from pathlib import Path
from config import HERE, config

KINDS = {"sw.js": "text/javascript", "words.js": "text/javascript", "backend.js": "text/javascript", "scenes.js": "text/javascript", "manifest.webmanifest": "application/manifest+json", "icon.png": "image/png"}
ALWAYS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Permissions-Policy": "microphone=(self), display-capture=(self), screen-wake-lock=(self)"}
def places():
    """Where the service is reached, and where the app is opened. The same unless `front` is named."""
    try: c = config()
    except RuntimeError: c = {}
    a = (c.get("address") or "").rstrip("/"); return a, (c.get("front") or a).rstrip("/")
def home():
    """The address of the site, which has the script that connects a whole computer. Empty for a service that was set up without one."""
    try: return (config().get("site") or "").rstrip("/")
    except RuntimeError: return ""
def welcome():
    """What somebody takes to their first agent: the address alone. How to use it comes with the connection."""
    a, _ = places(); return a and {"mcp": a + "/mcp"}
def split(): a, f = places(); return bool(a) and a != f
def version(): return hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("app.html", "words.js", "backend.js", "scenes.js"))).hexdigest()[:12]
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
    a, f = places(); at = (config().get("site") or "").rstrip("/")
    if not a or not at: raise SystemExit("musagetes site: name `address` and `site`, where this page will lie, in the configuration file")
    mail, who = str(config().get("contact") or ""), str(config().get("operator") or ""); texts = {x.name: x.read_text() for x in (HERE / "site").iterdir() if x.name in ("index.html", "privacy.html", "skill.md", "connect.sh", "llms.txt")}
    if any("{{CONTACT}}" in t for t in texts.values()) and not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", mail): raise SystemExit("musagetes site: name `contact`, the mail address for questions about privacy, in the configuration file")
    if any("{{OPERATOR}}" in t for t in texts.values()) and not who.strip(): raise SystemExit("musagetes site: name `operator`, the person or company that runs this service, in the configuration file")
    to = empty(to)
    for x in (HERE / "site").iterdir():
        if x.name in texts: (to / x.name).write_text(texts[x.name].replace("{{SITE}}", at).replace("{{APP}}", f).replace("{{API}}", a).replace("{{CONTACT}}", mail).replace("{{OPERATOR}}", html.escape(who)))
        elif x.suffix in (".webp", ".woff2", ".txt"): shutil.copyfile(x, to / x.name)
    shutil.copyfile(HERE / "icon.png", to / "icon.png"); say = lambda k, **h: {"source": k, "headers": [{"key": n.replace("_", "-"), "value": v} for n, v in h.items()]}
    (to / "vercel.json").write_text(json.dumps({"rewrites": [{"source": "/privacy", "destination": "/privacy.html"}] if "privacy.html" in texts else [], "headers": [say("/(.*)", X_Content_Type_Options="nosniff", Referrer_Policy="no-referrer", Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
        say("/skill.md", Content_Type="text/markdown; charset=utf-8", Access_Control_Allow_Origin="*"), say("/connect.sh", Content_Type="text/plain; charset=utf-8", Access_Control_Allow_Origin="*"), say("/llms.txt", Content_Type="text/plain; charset=utf-8", Access_Control_Allow_Origin="*")]}, indent=2) + "\n")
    print(f"{to}: the page for {at}")
def write(to):
    a, f = places()
    if not split() or not all(re.match(r"https://[^/]+$|http://localhost(:\d+)?$", x) for x in (a, f)): raise SystemExit("musagetes front: name `address`, where the service is reached, and `front`, where the pages will lie, in the configuration file")
    to = empty(to); page, csp = app(); (to / "index.html").write_text(page)
    for k in KINDS: shutil.copyfile(HERE / k, to / k)
    (to / "vercel.json").write_text(json.dumps({"rewrites": [{"source": "/t/:id", "destination": "/index.html"}],
        "headers": [{"source": "/(.*)", "headers": [{"key": k, "value": v} for k, v in {**ALWAYS, "Content-Security-Policy": csp}.items()]}]}, indent=2) + "\n")
    print(f"{to}: the pages for {f}, which speak to {a}")
