"""All that is somebody's own, as one zip that is written while it is sent: nothing of it is laid down here a second time.
What stands in it is read the way the app reads it, so what they deleted is not there either. No keys, no addresses of phones."""
import html, json, re, threading, urllib.parse, zipfile
from datetime import datetime
import files, store
from words import say, tongue
TWO = threading.BoundedSemaphore(2)                                             # one file at a time is in memory for each, and the smallest service has 1 GB
E = lambda t: html.escape(str(t), quote=True)
link_to = urllib.parse.quote
class Out:
    """A file that only goes on. What was written is taken out and sent."""
    def __init__(self): self.b = bytearray()
    def write(self, b): self.b += b; return len(b)
    def flush(self): pass
    def take(self): b = bytes(self.b); self.b.clear(); return b
def framed(title, page):
    """A report to look at without us: no scripts, no network, and it goes nowhere. The rules of this page are the frame's too, and hold it where it is, which a rule inside of the report could not."""
    return f'''<!doctype html><html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; frame-src 'none'; form-action 'none'; base-uri 'none'"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{E(title)}</title><style>html,body{{margin:0;height:100%}}iframe{{display:block;width:100%;height:100%;border:0}}</style><iframe sandbox srcdoc="{E(page.decode(errors="replace"))}"></iframe></html>'''.encode(errors="replace")
def kind(sound): return "webm" if sound[:4] == b"\x1aE\xdf\xa3" else "ogg" if sound[:4] == b"OggS" else "m4a"
def called(title): return re.sub(r"[^\w-]+", " ", title)[:60].strip() or "–"
def pack(who):
    """Its bytes, piece by piece. The first piece comes only when the database has given everything, so what goes wrong there can still be said."""
    d = store.belongings(who); out, gone = Out(), []; z = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1)
    def put(name, b, at, how=zipfile.ZIP_DEFLATED):
        i = zipfile.ZipInfo(name, datetime.fromisoformat(at).timetuple()[:6]); i.compress_type = how; i.external_attr = 0o644 << 16; z.writestr(i, b); return out.take()
    for t in d["todos"]:
        if not (key := t.pop("file")): continue
        try: b = files.get(key)
        except FileNotFoundError: gone.append(t["title"]); continue
        name = f"{t['added'][:10]} {called(t['title'])} {t['id']}.html"; t["report"], t["original"] = f"reports/{name}", f"originals/{name}.txt"; yield put(t["report"], framed(t["title"], b), t["added"]) + put(t["original"], b, t["added"])          # the original as text: opened as a page it could do what it likes
    for r in d["recordings"]:
        key, whole = r.pop("file"), r.pop("whole"); r["sound"] = None             # said in the page: something of it was deleted that could not be cut out, or not yet, or it is not there any more
        if not whole: continue
        try: b = files.get(key)
        except FileNotFoundError: continue
        r["sound"] = f"sound/{r['at'][:10]} {r['id']}.{kind(b)}"; yield put(r["sound"], b, r["at"], zipfile.ZIP_STORED)
    d["missing"] = gone
    yield put("data.json", json.dumps(d, ensure_ascii=False, indent=1).encode(errors="replace"), d["made"]) + put("index.html", index(d).encode(errors="replace"), d["made"])
    z.close(); yield out.take()
STYLE = """:root{color-scheme:light dark}body{max-width:720px;margin:0 auto;padding:32px 20px 80px;font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}h1{font-size:24px;margin:0 0 24px}
section{padding:18px 0;border-top:1px solid #8884}h2{font-size:17px;margin:0;display:flex;gap:16px;justify-content:space-between}time{font-weight:400;font-size:14px;opacity:.65;white-space:nowrap}
dl{margin:10px 0 0}dt{font-size:14px;opacity:.65;margin-top:8px}dd{margin:0}a{color:inherit;display:inline-block;padding:11px 0;margin:-11px 0}audio{display:block;width:100%;margin-top:14px}footer{padding:18px 0;border-top:1px solid #8884;font-size:14px;opacity:.65}"""
def index(d):
    """For the person: the newest first, what they said under what it is about."""
    said, heard, known = {}, {}, {t["id"] for t in d["todos"]}
    for a in reversed(d["answers"]): said.setdefault(a.get("todo") if a.get("todo") in known else a["id"], []).append(a)
    for r in d["recordings"]: heard.setdefault(r["todo"], []).append(r["sound"])
    def rows(rs): return "".join((f"<dt>{E(w)}</dt>" if (w := r.get("about") or r.get("place")) else "") + f"<dd>{E(r['text'])}</dd>" for r in rs)
    def one(title, at, link, rs, sounds):
        head = f'<a href="{E(link_to(link))}">{E(title)}</a>' if link else E(title)
        return f"<section><h2><span>{head}</span><time>{E(at[:10])}</time></h2>" + (f"<dl>{rows(rs)}</dl>" if rs else "") + "".join(f'<audio controls preload="none" src="{E(link_to(s))}"></audio>' if s else f"<p>{say('这段声音没有放进来。')}</p>" for s in sounds) + "</section>"
    own = [(t["added"], one(t["title"], t["added"], t.get("report"), [*(r for a in said.get(t["id"], []) for r in a["rows"]), *t["checking"], *({"about": q["text"], "text": "–"} for q in t["open"])], heard.get(t["id"], []))) for t in d["todos"]]
    old = [(a["at"], one(a["title"], a["at"], None, a["rows"], [])) for k, es in said.items() if k not in known for a in es if a["rows"]]          # older than the database: only the letter is left
    return f'<!doctype html><html lang="{"zh-Hans" if tongue() == "zh" else "en"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Musagetes</title><style>{STYLE}</style><h1>{E(d["name"])}</h1>' \
        + "".join(s for _, s in sorted(own + old, key=lambda x: x[0], reverse=True)) + (f"<section><h2>{say('这些报告的文件已经不在了')}</h2><dl>{rows([{'text': t} for t in d['missing']])}</dl></section>" if d["missing"] else "") \
        + (f"<footer>{say('originals 里是报告原件，存成文本。改成 .html 打开，里面的脚本可能会联网。')}</footer>" if any(t.get("original") for t in d["todos"]) else "") + "</html>"
