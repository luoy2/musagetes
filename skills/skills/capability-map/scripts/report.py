#!/usr/bin/env python3
"""Turns report.json into one self-contained HTML page, or says what is missing. Python 3.9+, nothing else.

  report.py report.json report.html --repo PATH

--repo compares the list of test files and every "file:line" in the evidence with the repository. It runs nothing there.
The fields are described in references/report.md. The look is the <style> of assets/report.html.
"""
import argparse
import fnmatch
import json
import re
import subprocess
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testfiles  # noqa: E402

STYLE = Path(__file__).resolve().parent.parent / "assets" / "report.html"
KINDS = ("end-to-end", "property", "differential", "unit", "helper")
CRUD = ("create", "find", "change", "delete")
LABELS = {
    "en": {
        "abilities": "Abilities", "chains": "Chains", "entries": "ways in", "reach": "tested from the real entry to the real result",
        "test_files": "test files", "changed": "What you pointed out", "open": "For you to decide", "mine": "I would:", "gaps": "The worst gaps today",
        "tested": "end to end", "partly": "partly", "untested": "not yet", "planned": "planned", "grid": "Create, find, change, delete",
        "thing": "Thing", "create": "Create", "find": "Find", "change": "Change", "delete": "Delete", "not_needed": "not needed", "missing": "missing",
        "property": "Property tests", "differential": "Differential tests", "there": "there today", "new": "new", "tests": "Every test file",
        "keep": "Keep", "show": "Show them", "size": "Files: {files}. Tests: {tests}.", "merge": "Merge", "drop": "Drop", "file": "File", "proves": "What it really proves", "kind": "Kind", "why": "Why", "into": "into",
        "count": "tests", "seconds": "s", "k_end-to-end": "end to end", "k_property": "property", "k_differential": "differential", "k_unit": "unit",
        "k_helper": "helper", "steps": "Steps", "done": "Done when", "engineering": "Engineering, not an ability",
        "dead": "Nothing uses it any more", "approve": "What your approval covers",
        "approve_steps": "{product}: do these {n} steps and nothing else: {steps}. No test file is deleted or merged.",
        "approve_delete": "{product}: delete the {n} test files listed in this report, as they stand at {commit}, and nothing else.",
        "faults": "Old faults put back on purpose", "fault": "Fault", "caught": "Caught by", "before": "Before", "after": "After",
    },
    "zh": {
        "abilities": "能力", "chains": "业务链", "entries": "个入口", "reach": "从真入口测到真结果",
        "test_files": "个测试文件", "changed": "你指出的，都改了", "open": "等你定", "mine": "我建议：", "gaps": "今天最要紧的缺口",
        "tested": "走通了", "partly": "只走了一部分", "untested": "还没有", "planned": "计划中", "grid": "增、查、改、删",
        "thing": "东西", "create": "增", "find": "查", "change": "改", "delete": "删", "not_needed": "不需要", "missing": "缺",
        "property": "属性测试", "differential": "差分测试", "there": "今天就有", "new": "要新写", "tests": "每一个测试文件",
        "keep": "留", "show": "展开", "size": "{files} 个文件，{tests} 条测试", "merge": "并", "drop": "删", "file": "文件", "proves": "真正证明了什么", "kind": "种类", "why": "理由", "into": "并进",
        "count": "条", "seconds": "秒", "k_end-to-end": "端到端", "k_property": "属性", "k_differential": "差分", "k_unit": "单元",
        "k_helper": "辅助", "steps": "步骤", "done": "怎么算做完", "engineering": "工程，不算能力",
        "dead": "没有东西再用它", "approve": "你批准的是什么",
        "approve_steps": "{product}：只做这 {n} 步，别的都不动：{steps}。不删、也不合并任何测试文件。",
        "approve_delete": "{product}：删除这份报告列出的 {n} 个测试文件（以提交 {commit} 时的内容为准），别的都不动。",
        "faults": "故意放回去的旧错", "fault": "旧错", "caught": "谁抓到的", "before": "之前", "after": "之后",
    },
}
# What the shared look has no name for: entries, and the steps of a chain inside an item.
EXTRA = """
code{font:14px/1.5 ui-monospace,Menlo,Consolas,monospace;font-weight:400}
h3{font-size:16px;margin:24px 0 8px}
.chain{list-style:decimal;padding-left:1.5em;margin-top:4px}
.list .chain li{background:none;border:0;padding:0}
td div{color:var(--muted);font-weight:400}
@media(min-width:641px){td:first-child{min-width:11.5em}}
"""


def esc(x):
    return escape(str(x))


def kinds(row):
    return row["kind"] if isinstance(row.get("kind"), list) else [row.get("kind", "")]


def labels(d):
    known = LABELS.get(d.get("lang", "en"), {})
    return {**known, **d.get("labels", {})}


def missing_labels(d):
    have = labels(d)
    lost = [k for k in LABELS["en"] if k not in have]
    return [f"No words for the language {d.get('lang')!r}: give \"labels\" with {', '.join(lost)}."] if lost else []


# ---- what must not be missing


def faults(d):
    if not d.get("product"):
        return ["product: what the approval is about, by name."]
    if "delete" in d:
        no = missing_labels(d)
        if not d["delete"].get("commit"):
            no.append("delete: no commit.")
        if not d["delete"].get("files"):
            no.append("delete: no files.")
        for r in d["delete"].get("files", []):
            if not r.get("why"):
                no.append(f"{r['file']}: no reason (why).")
            if any(c in r["file"] for c in "*?["):
                no.append(f"{r['file']}: name every file by itself, no patterns.")
        return no
    no = missing_labels(d)
    every = [a for g in d["groups"] for a in g["abilities"]]
    ids = [a["id"] for a in every]
    steps = [s for c in d["chains"] for s in c["steps"]]
    no += [f"The ability {i} is there twice." for i in sorted({i for i in ids if ids.count(i) > 1})]
    no += [f"A chain has the step {s}, which is not in the table." for s in sorted(set(steps) - set(ids))]
    for a in every:
        if a.get("state") not in ("live", "planned"):
            no.append(f"{a['id']}: state is live or planned.")
        if a.get("state") == "live":
            if a["id"] not in steps:
                no.append(f"{a['id']} is live and in no chain.")
            if not a.get("entries"):
                no.append(f"{a['id']} is live and has no entry.")
            if "tested" not in a:
                no.append(f"{a['id']}: tested is missing.")
    for o in d["objects"]:
        for k in CRUD:
            v = o.get(k)
            if not v:
                no.append(f"{o['name']}: {k} is empty. Give ids of abilities, \"not needed\" or \"missing\".")
            elif isinstance(v, str) and v not in ("not needed", "missing"):
                no.append(f"{o['name']}: {k} is ids of abilities, \"not needed\" or \"missing\".")
            elif not isinstance(v, str):
                no += [f"{o['name']}: {x} is not in the table." for x in (v["by"] if isinstance(v, dict) else v) if x not in ids]
                if isinstance(v, dict) and not v.get("but"):
                    no.append(f"{o['name']}: {k} has no \"but\".")
    placed = [e for a in every for e in a.get("entries", [])] + [e for x in d.get("engineering", []) for e in x["entries"]] + [x["entry"] for x in d.get("dead", [])]
    if not d.get("found"):
        no.append("found: the list of every entry that the searches brought up is missing.")
    known = {x["entry"]: x.get("same_as") for x in d.get("found", [])}
    for e, same in known.items():
        if e not in placed and not (same and same != e and same in known):
            no.append(f"{e}: found, and neither in an ability nor in engineering nor in dead.")
    no += [f"{e}: in the table, and not in found." for e in placed if e not in known]
    if not 1 <= len(d.get("summary", [])) <= 3:
        no.append("summary: one to three sentences.")
    if len(d.get("open", [])) > 3:
        no.append("open: three at most. Settle the rest yourself.")
    if len(d.get("gaps", [])) > 8:
        no.append("gaps: eight at most, the worst ones.")
    no += [f"The gap {g['what']!r} has no evidence." for g in d.get("gaps", []) if not g.get("evidence")]
    no += [f"The step {s['what']!r} does not say when it is done." for s in d["steps"] if not s.get("done")]
    if not d.get("tests_note"):
        no.append("tests_note: say who runs the tests, when, and whether the times were measured.")
    files = [r["file"] for r in d["tests"]]
    for r in d["tests"]:
        f, v = r["file"], r.get("verdict")
        if not r.get("proves"):
            no.append(f"{f}: proves is empty.")
        if not set(kinds(r)) <= set(KINDS):
            no.append(f"{f}: kind is one or more of {', '.join(KINDS)}.")
        if v not in ("keep", "merge", "drop"):
            no.append(f"{f}: verdict is keep, merge or drop.")
        if v in ("merge", "drop") and not r.get("why"):
            no.append(f"{f}: {v} needs a reason (why).")
        if v == "merge" and r.get("into") not in files:
            no.append(f"{f}: into must name another test file of this list.")
        if v != "keep" and "*" in f:
            no.append(f"{f}: only what stays may be written as a pattern.")
        no += [f"{f}: {x} is not in the table." for x in r.get("abilities", []) if x not in ids]
    return no


def inside(root, name):
    """The file of this name in the folder, or None: nothing outside of it is read, also not through a link."""
    root = Path(root).resolve()
    path = (root / name).resolve()
    return path if path.is_file() and path.is_relative_to(root) else None

def against(d, repo):
    """What the page says about files and commits, checked in the repository."""
    if "delete" in d:
        return testfiles.approved(repo, d["delete"])[1]
    no, real = [], {r["file"]: r for r in testfiles.listing(repo)}
    for r in d["tests"]:
        hit = [n for n in real if n == r["file"] or "*" in r["file"] and fnmatch.fnmatch(n, r["file"])]
        if not hit:
            no.append(f"{r['file']}: not among the test files of the repository.")
        elif "*" in r["file"] and r.get("files") != len(hit):
            no.append(f"{r['file']}: files is {len(hit)}.")
        elif r.get("tests") != sum(real[n]["tests"] for n in hit):
            no.append(f"{r['file']}: {r.get('tests')} tests here, {sum(real[n]['tests'] for n in hit)} in the repository.")
    rows = [r["file"] for r in d["tests"]]
    no += [f"{n}: a test file that the report does not list." for n in real if not any(n == f or "*" in f and fnmatch.fnmatch(n, f) for f in rows)]
    for g in d.get("gaps", []):
        places = re.findall(r"([\w@./+\-]+\.\w+):(\d+)", g["evidence"])
        commits = [c for c in re.findall(r"\b[0-9a-f]{7,40}\b", g["evidence"]) if re.search(r"\d", c) and re.search(r"[a-f]", c)]
        if not places and not commits:
            no.append(f"The gap {g['what']!r}: name a file:line or a commit.")
        for name, line in places:
            path = inside(repo, name)
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path else None
            if lines is None:
                no.append(f"{name}: named as evidence, and not there.")
            elif not 0 < int(line) <= len(lines) or not lines[int(line) - 1].strip():
                no.append(f"{name}:{line}: nothing stands on this line.")
        for c in commits:
            if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", c + "^{commit}"], capture_output=True).returncode:
                no.append(f"{c}: named as evidence, and no commit of this repository.")
    return no


# ---- the page


def table(heads, rows):
    """The first row holds the names of the columns: a tapped cell is told to the agent with them."""
    top = "".join(f"<th>{esc(h)}</th>" for h in heads)
    body = "".join("<tr>" + "".join(("<td>" if not i else f'<td data-k="{esc(h)}">') + c + "</td>" for i, (h, c) in enumerate(zip(heads, r))) + "</tr>" for r in rows)
    return f"<table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table>"


def tag(word, how):
    return f' <span class="tag {how}">{esc(word)}</span>'


def sub(text):
    return f"<div>{esc(text)}</div>" if text else ""


def codes(entries):
    return "<div>" + " · ".join(f"<code>{esc(e)}</code>" for e in entries) + "</div>" if entries else ""


def items(rows):
    return '<ul class="list">' + "".join(f"<li>{r}</li>" for r in rows) + "</ul>"


def numbers(pairs):
    return '<ul class="nums">' + "".join(f"<li><b>{esc(n)}</b>{esc(w)}</li>" for n, w in pairs) + "</ul>"


def shown_seconds(r, L):
    return f"{r['seconds']:g} {L['seconds']}" if "seconds" in r else ""


def test_rows(rows, L, name):
    out = []
    for r in rows:
        size = " · ".join(x for x in (f"{r['tests']} {L['count']}" if r.get("tests") else "", shown_seconds(r, L), r.get("runs", "")) if x)
        able = ", ".join(name[i] for i in r.get("abilities", []))
        why = (f"{esc(L['into'])} <code>{esc(r['into'])}</code>. " if r.get("into") else "") + esc(r.get("why", ""))
        out.append([f"<code>{esc(r['file'])}</code>{sub(size)}", esc(r["proves"]) + sub(able), esc(", ".join(L["k_" + k] for k in kinds(r))), why])
    return out


def body(d):
    L = labels(d)
    out = [f"<h1>{esc(d['title'])}</h1>"]
    if d.get("source"):
        out.append(f'<p class="meta">{esc(d["source"])}</p>')
    if d.get("summary"):
        out.append('<ul class="lead">' + "".join(f"<li>{esc(s)}</li>" for s in d["summary"]) + "</ul>")

    def part(title, inner):
        if inner:
            out.append(f"<h2>{esc(title)}</h2>{inner}")

    def told(key, a, b, before=""):
        rows = d.get(key, [])
        part(L[key], rows and items(f"<b>{esc(x[a])}</b>{sub(before + x[b])}" for x in rows))

    if "delete" in d:
        n = d.get("numbers")
        if n:
            keys = [k for k in ("files", "tests", "seconds") if k in n["before"]]
            word = {"files": L["test_files"], "tests": L["count"], "seconds": L["seconds"]}
            out.append(numbers((f"{n['before'][k]:g} → {n['after'][k]:g}", word[k]) for k in keys))
        old = d.get("faults", [])
        part(L["faults"], old and table([L["fault"], L["caught"]], [[esc(f["fault"]) + sub(f.get("commit")), f"<code>{esc(f['caught_by'])}</code>"] for f in old]))
        files = d["delete"]["files"]
        rows = [[f"<code>{esc(r['file'])}</code>{sub(shown_seconds(r, L))}", esc(r["why"])] for r in files]
        out.append(f'<div class="ask"><h2>{esc(L["approve"])}</h2><p>{esc(approval(d))}</p></div>' + table([L["file"], L["why"]], rows))
        return "".join(out)

    every = [a for g in d["groups"] for a in g["abilities"]]
    name = {a["id"]: a["name"] for a in every}
    live = [a for a in every if a["state"] == "live"]
    ways = {e for a in [*live, *d.get("engineering", [])] for e in a.get("entries", [])}
    listed = sum(r.get("files", 1) for r in d["tests"])
    out.append(numbers([(len(live), L["abilities"]), (len(ways), L["entries"]), (f"{sum(bool(a['tested'] and not a.get('reaches')) for a in live)} / {len(live)}", L["reach"]), (listed, L["test_files"])]))
    told("changed", "said", "did")
    told("open", "question", "mine", L["mine"] + " ")
    told("gaps", "what", "evidence")

    def mark(a):
        if a["state"] == "planned":
            return tag(L["planned"], "")
        return tag(L["partly"], "wait") if a["tested"] and a.get("reaches") else tag(L["tested"], "ok") if a["tested"] else tag(L["untested"], "bad")

    part(L["abilities"], "".join(
        f"<h3>{esc(g['name'])}</h3>" + items(f'<b>{esc(a["name"])}</b>{mark(a)}{sub(a.get("reaches"))}{codes(a.get("entries", []))}' for a in g["abilities"])
        for g in d["groups"]))

    def cell(v):
        if isinstance(v, dict):
            return "<br>".join(esc(name[x]) for x in v["by"]) + sub(v["but"])
        if isinstance(v, list):
            return "<br>".join(esc(name[x]) for x in v)
        return sub(L["not_needed"]) if v == "not needed" else tag(L["missing"], "bad")

    part(L["grid"], d["objects"] and table([L["thing"], *(L[k] for k in CRUD)], [[f"<b>{esc(o['name'])}</b>", *(cell(o[k]) for k in CRUD)] for o in d["objects"]]))
    part(L["chains"], items(f'<b>{esc(c["name"])}</b><ol class="chain">' + "".join(f"<li>{esc(name[s])}</li>" for s in c["steps"]) + "</ol>" for c in d["chains"]))
    for key, a, b in (("properties", "rule", "varies"), ("differentials", "pair", "why")):
        rows = d.get(key, [])
        part(L["property" if key == "properties" else "differential"], rows and items(
            f'<b>{esc(x[a])}</b>{tag(L["there"], "ok") if x.get("today") else tag(L["new"], "wait")}{sub(x[b])}' for x in rows))
    heads, lists = [L["file"], L["proves"], L["kind"], L["why"]], []
    for v in ("drop", "merge"):
        rows = [r for r in d["tests"] if r["verdict"] == v]
        if rows:
            lists.append(f"<h3>{esc(L[v])} · {len(rows)}</h3>" + table(heads, test_rows(rows, L, name)))
    # What stays is folded, one fold for each kind: a decision is wanted only on the rest.
    folds = []
    for k in KINDS:
        rows = [r for r in d["tests"] if r["verdict"] == "keep" and kinds(r)[0] == k]
        if rows:
            size = L["size"].format(files=sum(r.get("files", 1) for r in rows), tests=sum(r.get("tests") or 0 for r in rows))
            told_why = any(r.get("why") for r in rows)
            shown = [[r[0], r[1], *(r[3:] if told_why else [])] for r in test_rows(rows, L, name)]
            folds.append(f"<li><b>{esc(L['k_' + k])}</b><div>{esc(size)}</div><details><summary>{esc(L['show'])}</summary>"
                         + table([heads[0], heads[1], *(heads[3:] if told_why else [])], shown) + "</details></li>")
    if folds:
        lists.append(f'<h3>{esc(L["keep"])}</h3><ul class="list">{"".join(folds)}</ul>')
    part(L["tests"], f"<p>{esc(d['tests_note'])}</p>" + "".join(lists))
    part(L["engineering"], d.get("engineering") and items(f'<b>{esc(e["name"])}</b>{codes(e["entries"])}' for e in d["engineering"]))
    told("dead", "entry", "why")
    part(L["steps"], '<ol class="steps">' + "".join(
        f'<li><b>{esc(s["what"])}</b> {esc(s.get("time", ""))}<div>{esc(L["done"])}: {esc(s["done"])}</div></li>' for s in d["steps"]) + "</ol>")
    out.append(f'<div class="ask"><h2>{esc(L["approve"])}</h2><p>{esc(approval(d))}</p></div>')
    return "".join(out)


def approval(d):
    L = labels(d)
    if "delete" in d:
        return L["approve_delete"].format(product=d["product"], n=len(d["delete"]["files"]), commit=d["delete"]["commit"])
    return L["approve_steps"].format(product=d["product"], n=len(d["steps"]), steps="; ".join(f"{i}. {s['what']}" for i, s in enumerate(d["steps"], 1)))


def counted(d):
    """For the sentences at the top: these numbers are not to be counted by hand."""
    if "delete" in d:
        return f"{len(d['delete']['files'])} files to delete"
    live = [a for g in d["groups"] for a in g["abilities"] if a["state"] == "live"]
    part = sum(bool(a["tested"] and a.get("reaches")) for a in live)
    full = sum(bool(a["tested"]) for a in live) - part
    says = ", ".join(f"{sum(r.get('files', 1) for r in d['tests'] if r['verdict'] == v)} {v}" for v in ("keep", "merge", "drop"))
    return f"{len(live)} abilities live: {full} tested end to end, {part} partly, {len(live) - full - part} not. Test files: {says}. {len(d['found'])} entries found."


def page(d):
    found = re.search(r"<style[^>]*>(.*?)</style>", STYLE.read_text(encoding="utf-8"), re.S)
    if not found:
        sys.exit(f"{STYLE} has no <style>.")
    return (f'<!doctype html>\n<html lang="{esc(d.get("lang", "en"))}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(d["title"])}</title><style>{found.group(1)}{EXTRA}</style></head><body><main>{body(d)}</main></body></html>\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("json")
    ap.add_argument("html")
    ap.add_argument("--repo", help="the repository the report is about")
    a = ap.parse_args(argv)
    d = json.loads(Path(a.json).read_text(encoding="utf-8"))
    for key in ("tests", "found"):
        if isinstance(d.get(key), str):
            path = inside(Path(a.json).parent, d[key])
            if not path:
                sys.exit(f"{d[key]}: {key!r} has to name a file in the folder of the report.")
            d[key] = json.loads(path.read_text(encoding="utf-8"))
    no = faults(d)
    if not no and a.repo:
        no = against(d, a.repo)
    if no:
        sys.exit("No report yet:\n" + "\n".join(no))
    Path(a.html).write_text(page(d), encoding="utf-8")
    print(f"{a.html}\n{'' if a.repo else 'Not compared with a repository (--repo).' + chr(10)}Counted: {counted(d)}\nApproval: {approval(d)}")


if __name__ == "__main__":
    main()
