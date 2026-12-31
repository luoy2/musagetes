"""A copy of the product to try out: its own state folder, database and port, made-up work of a made-up company, and nobody's real data. It runs until it is ended, and leaves nothing.
  .venv/bin/python test/trial.py [--speech] [--english]
  --speech: words are really heard, by the speech service of this computer's configuration. Otherwise tones stand for words, see test_chains.py
  --english: the same work in English. The app itself follows the language of the browser"""
import http.server, json, os, signal, sys, threading, time
from pathlib import Path
from test_flow import Installed
from test_chains import Front
LOOK = "<style>body{font:17px/1.6 system-ui;margin:0 auto;max-width:46em;padding:24px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ccc;padding:8px;text-align:left}</style>"
PRICE = f"<title>涨价方案</title>{LOOK}<h1>咖啡豆订阅明年涨价</h1><p>生豆成本今年涨了 31%。现价每月 68 元，毛利从 42% 掉到 24%。</p><h2>三个方案</h2><table><tr><th>方案<th>月价<th>预计流失<th>毛利</tr><tr><td>只对新客涨<td>78 元<td>2%<td>31%</tr><tr><td>全部涨<td>78 元<td>9%<td>38%</tr><tr><td>不涨，减到 200 克<td>68 元<td>12%<td>36%</tr></table><h2>怎么通知老客户</h2><p>提前 30 天发邮件，附上生豆价格。邮件标题：「关于明年的豆子」。</p><h2>风险</h2><p>去年 3 月涨过一次，当月退订 6.4%。两次涨价间隔不到一年。</p>"
HOME = f"<title>新版首页</title>{LOOK}<h1>新版首页改了什么</h1><p>首屏换成烘焙日期，订阅按钮从页脚移到标题下面。</p><h2>试了两周</h2><p>点进订阅页的人从 3.1% 升到 4.4%，样本 5,200 人。</p><h2>还没做</h2><p>手机上图片加载要 4 秒。</p>"
DONE = f"<title>十一月退货分析</title>{LOOK}<h1>十一月退货分析</h1><p>退货 47 单，其中 29 单是包装漏气，集中在 11 月 12 日那一批。</p>"
ASKS = [{"id": "gift", "text": "圣诞礼盒卖到哪天？", "why": "仓库 12 月 28 日盘点，盘点当天不能发货。不答就按 26 日停。", "options": [{"label": "12 月 26 日", "detail": "来得及在盘点前全部发完"}, {"label": "12 月 31 日", "detail": "多卖约 40 盒，盘点推迟一天"}], "recommended": "12 月 26 日"},
        {"id": "cup", "text": "随单送的杯子用哪种？", "why": "供应商今天下班前要数量。", "options": [{"label": "陶瓷", "detail": "每只 9 元，破损约 3%"}, {"label": "不锈钢", "detail": "每只 14 元"}], "recommended": "陶瓷"}]
WORK = [("price.html", PRICE, "--approve", "全部老客户明年 1 月起涨到 78 元"), ("home.html", HOME), ("done.html", DONE, "--final")], ASKS, "圣诞礼盒"
PRICE = f"<title>Price increase</title>{LOOK}<h1>Coffee subscription prices go up next year</h1><p>Green coffee costs 31% more than last year. At $18 a month our margin fell from 42% to 24%.</p><h2>Three options</h2><table><tr><th>Option<th>Monthly price<th>Expected to cancel<th>Margin</tr><tr><td>New customers only<td>$21<td>2%<td>31%</tr><tr><td>Everybody<td>$21<td>9%<td>38%</tr><tr><td>Same price, 200 g bags<td>$18<td>12%<td>36%</tr></table><h2>How we tell existing customers</h2><p>An email 30 days ahead, with the price of green coffee in it. Subject: “About your beans next year”.</p><h2>Risks</h2><p>We raised prices last March, and 6.4% cancelled that month. This would be the second increase in less than a year.</p>"
HOME = f"<title>New home page</title>{LOOK}<h1>What changed on the new home page</h1><p>The first screen now shows the roasting date. The Subscribe button moved from the footer to just below the headline.</p><h2>Two weeks of testing</h2><p>Visitors who opened the subscription page went from 3.1% to 4.4%, out of 5,200 people.</p><h2>Not done yet</h2><p>Pictures take 4 seconds to load on a phone.</p>"
DONE = f"<title>November returns</title>{LOOK}<h1>Returns in November</h1><p>47 orders came back. 29 of them had bags that leaked air, almost all from the batch of November 12.</p>"
ASKS = [{"id": "gift", "text": "When do we stop selling the holiday gift box?", "why": "The warehouse counts its stock on December 28 and cannot ship that day. Without an answer we stop on the 26th.", "options": [{"label": "December 26", "detail": "Everything ships before the count"}, {"label": "December 31", "detail": "About 40 more boxes, and the count moves by a day"}], "recommended": "December 26"},
        {"id": "cup", "text": "Which cup goes with each order?", "why": "The supplier needs the quantity by the end of today.", "options": [{"label": "Ceramic", "detail": "$1.30 each, about 3% break"}, {"label": "Stainless steel", "detail": "$2.00 each"}], "recommended": "Ceramic"}]
ENGLISH = [("price.html", PRICE, "--approve", "Everybody pays $21 a month from January"), ("home.html", HOME), ("done.html", DONE, "--final")], ASKS, "Holiday gift box"
class Trial(Installed):
    @classmethod
    def setUpClass(c):
        if "--speech" in sys.argv: c.proxy = ""
        super().setUpClass()
        if "--speech" in sys.argv:
            real = json.loads((Path.home() / ".config/musagetes/config.json").read_text())["speech"]; f = c.home / ".config/musagetes/config.json"; f.write_text(json.dumps({**json.loads(f.read_text()), "speech": real})); (c.home / "ssh").unlink(); os.killpg(c.service.pid, 9); c.service.wait(); c.serve()
        c.front = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Front); c.front.to, c.front.owner, c.front.cut = c.port, c.owner, ""; threading.Thread(target=c.front.serve_forever, daemon=True).start()
if __name__ == "__main__":
    for s in (signal.SIGTERM, signal.SIGINT): signal.signal(s, lambda *_: sys.exit())
    try:
        Trial.setUpClass(); t = Trial("run_"); me = "claude:00000000-0000-4000-8000-000000000001"; reports, asks, title = ENGLISH if "--english" in sys.argv else WORK
        for name, text, *more in reports: f = t.home / name; f.write_text(text); r = t.run_("send", str(f), *more, me=me); assert not r.returncode, r.stderr
        f = t.home / "ask.json"; f.write_text(json.dumps(asks, ensure_ascii=False)); r = t.run_("ask", str(f), "--title", title, me=me); assert not r.returncode, r.stderr
        t.start(t.cmd, "listen", me=me, stdout=open(t.home / "agent.txt", "w"))
        print(f"页面 http://127.0.0.1:{t.front.server_port}/\nagent 收到的 {t.home}/agent.txt\nagent 的命令 env HOME={t.home} MUSAGETES_PORT={t.port} CLAUDE_CODE_SESSION_ID={me[7:]} {t.cmd} read\n结束：kill {os.getpid()}", flush=True)
        while True: time.sleep(3600)
    finally: Trial.doClassCleanups()
