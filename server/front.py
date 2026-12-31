"""The pages of the app: app.html and what it loads. The service gives them out itself; with `front` in the configuration they lie at any place that serves files, and speak to the service at `address`.
`musagetes front <folder>` writes that place, with a vercel.json that says the same headers, and says them to Cloudflare too. Both addresses must be under one domain (app.example.com, api.example.com), or the browser keeps the sign-in from the pages."""
import hashlib, html, json, re, shutil
from pathlib import Path
from config import REPO, config
import counts

KINDS = {"sw.js": "text/javascript", "words.js": "text/javascript", "backend.js": "text/javascript", "scenes.js": "text/javascript", "clip.js": "text/javascript", "own.js": "text/javascript", "manifest.webmanifest": "application/manifest+json", "icon.png": "image/png"}
ALWAYS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Permissions-Policy": "microphone=(self), display-capture=(self), screen-wake-lock=(self)"}
# What Vercel adds to every file by itself, and Cloudflare only when it is told; and the kinds of file that Cloudflare calls otherwise.
ALONE = {"Strict-Transport-Security": "max-age=63072000", "Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=0, must-revalidate"}
CALLED = {".js": "application/javascript; charset=utf-8", ".webmanifest": "application/manifest+json; charset=utf-8"}
def places():
    """Where the service is reached, and where the app is opened. The same unless `front` is named."""
    try: c = config()
    except RuntimeError: c = {}
    a = (c.get("address") or "").rstrip("/"); return a, (c.get("front") or a).rstrip("/")
def home():
    """The address of the site, which has the script that connects a whole computer. Empty for a service that was set up without one."""
    try: return (config().get("site") or "").rstrip("/")
    except RuntimeError: return ""
def film():
    """The address of the tutorial, where the site has one."""
    return home() + "/tutorial.mp4" if home() and (REPO / "site/tutorial.mp4").is_file() else ""
def welcome():
    """What somebody takes to their first agent: the address alone. How to use it comes with the connection."""
    a, _ = places(); return a and {"mcp": a + "/mcp"}
def split(): a, f = places(); return bool(a) and a != f
def version(): return hashlib.sha256(b"".join((REPO / "web" / f).read_bytes() for f in ("app.html", "words.js", "backend.js", "holding.js", "scenes.js", "clip.js", "own.js"))).hexdigest()[:12]
IN = ("words.js", "backend.js", "holding.js", "scenes.js")
def app(filmed=False):
    """app.html, and its rules for the browser. The scripts it cannot begin without stand in the page itself: fetched one by one, each could stay away, and until it is there WebKit paints nothing at all. Those that a page from before names are still given out alone (KINDS). filmed: with the question whether this page may be recorded."""
    v = {"VERSION": version(), "SERVICE": places()[0] if split() else ""}; there = v["SERVICE"] or "'self'"
    page = re.sub("__([A-Z]+)__", lambda m: json.dumps(v[m[1]]).replace("<", "\\u003c"), (REPO / "web/app.html").read_text())
    for f in IN:
        tag, text = f'<script src="/{f}"></script>', script(f, filmed)
        if page.count(tag) != 1 or re.search("</script|<!--", text, re.I): raise RuntimeError(f"{f} cannot stand in app.html")          # it would end there, or be left out
        page = page.replace(tag, f"<script>\n{text}</script>")
    return page, \
        f"default-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src {there}; frame-src {there}; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
def only_with(text, **have):
    """What a page says only with a setting stands between <!--name--> and <!--/name-->, what it says only without it between <!--no name--> and <!--/no name-->."""
    for k, on in have.items():
        for mark, stays in ((k, on), ("no " + k, not on)): text = re.sub(f"<!--{mark}-->(.*?)<!--/{mark}-->", r"\1" if stays else "", text, flags=re.S)
    return text
# Only backend.js knows whose page it is. So where the app is recorded it also asks whether it may be: yes only to an answer for that very person, and not after somebody else has signed in.
OTHER = "    get other() { return other },\n"; MAY = OTHER + "    async film() { await known; return (await call('film', undefined, { tries: 4 })).film === true && !!first && !other },\n"
def script(f, filmed=False): text = (REPO / "web" / f).read_text(); return text.replace(OTHER, MAY) if filmed and f == "backend.js" else text
def looks():
    """The classes and the fonts that the style of the app has, read out of it each time, so that no list grows old. posthog/rules.js lets no others through."""
    style = re.sub(r"/\*.*?\*/", " ", re.search(r"<style>(.*?)</style>", (REPO / "web/app.html").read_text(), re.S)[1], flags=re.S); names = r"-?[a-zA-Z_][\w-]*"
    fonts = " ".join(re.findall(r"font(?:-family)?\s*:([^;}]*)", re.sub(r'"[^"]*"', "", style)))
    return {"{{CLASSES}}": re.findall(rf"\.({names})", re.sub(r"\{[^{}]*\}", " ", style)), "{{FONTS}}": re.findall(rf"(?<![\w.%-]){names}", fonts)}
def counted(to):
    """The scripts that count and record, with their licence: from our own address, never from PostHog's."""
    (to / "posthog").mkdir(exist_ok=True); [shutil.copyfile(x, to / "posthog" / x.name) for x in (REPO / "posthog").iterdir()]; f = to / "posthog/rules.js"; text = f.read_text()
    for k, names in looks().items(): text = text.replace(k, " ".join(sorted({*names})))
    f.write_text(text)
def args(*a): return ", ".join(json.dumps(x).replace("<", "\\u003c") for x in a)
def posthog():
    try: return counts.project()
    except counts.Wrong as e: raise SystemExit(f"musagetes: {e}") from None
def empty(to):
    to = Path(to)
    if to.exists() and any(to.iterdir()) and not (to / "vercel.json").exists(): raise SystemExit(f"musagetes: {to} holds something else")
    to.mkdir(parents=True, exist_ok=True); return to
def rules(to, v):
    """Headers and addresses for whichever place the folder is brought to. v is all there is, and is vercel.json; what Cloudflare reads is worked out from it, file by file."""
    (to / "vercel.json").write_text(json.dumps(v, indent=2) + "\n"); ways = {"/": "/index.html", **{r["source"]: r["destination"] for r in v["rewrites"]}}; ours = ("_headers", "_redirects", "wrangler.json", "ranges.js")
    files = sorted("/" + x.relative_to(to).as_posix() for x in to.rglob("*") if x.is_file() and not any(n.startswith(".") for n in x.relative_to(to).parts) and x.name not in (*ours, "vercel.json")); films = [f for f in files if f.endswith(".mp4")]
    def told(p): kind = CALLED.get(Path(ways.get(p, p)).suffix); return {**ALONE, **({"Content-Type": kind} if kind else {}), **{h["key"]: h["value"] for r in v["headers"] if re.fullmatch(r["source"], p) for h in r["headers"]}}
    # Cloudflare goes by the order of the letters, not of the lines, and joins what is said twice. "/" comes before "/*" and could take nothing back; so "/*" says what holds for the home page, and every other address takes back what differs
    home = told("/"); lines = ["/*", *(f"  {k}: {x}" for k, x in home.items())]
    for p in (*files, *ways):
        its = told(p); differs = [f"  ! {k}" for k in home if its.get(k) != home[k]] + [f"  {k}: {x}" for k, x in its.items() if home.get(k) != x]
        if differs: lines += [p, *differs]
    (to / "_headers").write_text("\n".join(lines) + "\n"); (to / "_redirects").write_text("".join(f"{a} {b} 200\n" for a, b in ways.items()))
    # html_handling: an address is what vercel.json says, and /privacy.html is not sent on to /privacy. Only the film goes through a program
    if films: shutil.copyfile(REPO / "site/ranges.js", to / "ranges.js")
    (to / "wrangler.json").write_text(json.dumps({"compatibility_date": "2026-12-01", "workers_dev": False, "preview_urls": False, "observability": {"enabled": False}, **({"main": "ranges.js"} if films else {}), "assets": {"directory": ".", "html_handling": "none", **({"binding": "ASSETS", "run_worker_first": films} if films else {})}}, indent=2) + "\n")
    (to / ".assetsignore").write_text("vercel.json\nwrangler.json\nranges.js\n.*\n"); (to / ".vercelignore").write_text("".join(f"/{n}\n" for n in ours) + ".*\n")          # neither gives out what is for the other
def site(to):
    """The page that says what this is, with the guide for agents: for the address people are told, `site` in the configuration."""
    a, f = places(); at = (config().get("site") or "").rstrip("/")
    if not a or not at: raise SystemExit("musagetes site: name `address` and `site`, where this page will lie, in the configuration file")
    more = REPO / "hosted/site"; priced = more.is_dir() and config().get("price_page") is True; said = (more / "more.html").read_text() if priced else ""; part = lambda m: (x := re.search(f"<!--{m[1]}-->(.*?)<!--/{m[1]}-->", said, re.S)) and x[1] or ""          # what the pages say more where people can pay
    mail, who = str(config().get("contact") or ""), str(config().get("operator") or ""); texts = {x.name: x.read_text() for x in (REPO / "site").iterdir() if x.name in ("index.html", "privacy.html", "self-host.html", "skill.md", "card.md", "connect.sh", "llms.txt") or x.name == "support.html" and config().get("support_page") is True} | ({"terms.html": (more / "terms.html").read_text()} if priced else {})          # these are public only where somebody said so
    if any("{{CONTACT}}" in t for t in texts.values()) and not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", mail): raise SystemExit("musagetes site: name `contact`, the mail address for questions about privacy, in the configuration file")
    if any("{{OPERATOR}}" in t for t in texts.values()) and not who.strip(): raise SystemExit("musagetes site: name `operator`, the person or company that runs this service, in the configuration file")
    ph = posthog(); start = ph and args(*ph[:2], f) or ""; to = empty(to); ph and counted(to); [(to / x).unlink(missing_ok=True) for x in ("support.html", "terms.html") if x not in texts]          # the folder may be from a time when it was public
    for x in (*(REPO / "site").iterdir(), *([more / "terms.html"] if priced else [])):
        if x.name in texts: (to / x.name).write_text(only_with(re.sub(r"\{\{MORE:(\w+)\}\}", part, texts[x.name]), counted=ph, steps=ph and ph.steps, recorded=ph and ph.notice, priced=priced).replace("{{POSTHOG}}", start).replace("{{SITE}}", at).replace("{{APP}}", f).replace("{{API}}", a).replace("{{CONTACT}}", mail).replace("{{OPERATOR}}", html.escape(who)))
        elif x.suffix in (".webp", ".woff2", ".txt") or x.name == "tutorial.mp4": shutil.copyfile(x, to / x.name)
    (to / "style").mkdir(exist_ok=True); [shutil.copyfile(x, to / "style" / x.name) for x in (REPO / "skills/style").iterdir()]          # the form for a report, which the guide names; the plugin with the skills holds the same files
    (to / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {at}/sitemap.xml\n"); pages = ["", *(x for x in ("privacy", "terms", "self-host", "support") if x + ".html" in texts)]
    (to / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(f"<url><loc>{at}/{x}</loc></url>\n" for x in pages) + "</urlset>\n")
    shutil.copyfile(REPO / "web/icon.png", to / "icon.png"); say = lambda k, **h: {"source": k, "headers": [{"key": n.replace("_", "-"), "value": v} for n, v in h.items()]}
    policy = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    rules(to, {"rewrites": [{"source": "/" + x, "destination": f"/{x}.html"} for x in ("privacy", "terms", "self-host", "support") if x + ".html" in texts], "headers": [say("/(.*)", X_Content_Type_Options="nosniff", Referrer_Policy="no-referrer"),
        say("/((?!index[.]html$|tutorial[.]mp4$).+)", Content_Security_Policy=policy), say("/tutorial.mp4", Content_Security_Policy=policy + "; media-src 'self'"),          # opened by itself, the film is a page that plays itself
        *(say(x, Content_Security_Policy=(policy.replace("script-src", "script-src 'self'") + "; connect-src " + ph[1] if ph else policy) + "; media-src 'self'") for x in ("/", "/index.html")),
        *(say(f"/{x}.md", Content_Type="text/markdown; charset=utf-8", Access_Control_Allow_Origin="*") for x in ("skill", "card")), say("/connect.sh", Content_Type="text/plain; charset=utf-8", Access_Control_Allow_Origin="*"), say("/llms.txt", Content_Type="text/plain; charset=utf-8", Access_Control_Allow_Origin="*"),
        *(say(f"/style/{x}.md", Content_Type="text/markdown; charset=utf-8", Access_Control_Allow_Origin="*") for x in ("STYLE", "ASKING"))]})
    print(f"{to}: the page for {at}")
def write(to):
    a, f = places()
    if not split() or not all(re.match(r"https://[^/]+$|http://localhost(:\d+)?$", x) for x in (a, f)): raise SystemExit("musagetes front: name `address`, where the service is reached, and `front`, where the pages will lie, in the configuration file")
    ph = posthog() if counts.section().get("notice") else None; to = empty(to); page, csp = app(bool(ph))          # where nothing is recorded the pages are the same, and no key is asked for
    if ph: counted(to); i = page.rindex("</html>"); page, csp = page[:i] + f'<script type="module">import {{ app }} from "/posthog/app.js"; app({args(*ph[:2])}, backend)</script>\n' + page[i:], csp.replace(f"connect-src {a}", f"connect-src {a} {ph.at}")
    (to / "index.html").write_text(page)
    for k in KINDS: shutil.copyfile(REPO / "web" / k, to / k)
    if ph: (to / "backend.js").write_text(script("backend.js", True))
    rules(to, {"rewrites": [{"source": "/t/:id", "destination": "/index.html"}],
        "headers": [{"source": "/(.*)", "headers": [{"key": k, "value": v} for k, v in {**ALWAYS, "Content-Security-Policy": csp}.items()]}]})
    print(f"{to}: the pages for {f}, which speak to {a}")
