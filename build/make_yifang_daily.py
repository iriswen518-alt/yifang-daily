#!/usr/bin/env python3
"""宜芳日報（網頁版）：美股市場／台股市場／新聞頭條。
2026-12-23 建。數據與個股變動沿用 make_market_daily_pdf.py，零 Claude。
用法：python3 make_yifang_daily.py [--no-llm] [--open]
輸出：~/Desktop/工作/市場快報/宜芳日報_YYYY-MM-DD.html
"""

import datetime as dt
import html
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import make_market_daily_pdf as M
except ImportError:  # 2026-12-25 雲端（GitHub Actions）：只帶公開市場函式的 market_core
    import market_core as M

US_IDX = [
    ("道瓊工業", "^DJI", 0),
    ("標普500", "^GSPC", 0),
    ("那斯達克", "^IXIC", 0),
    ("費城半導體", "^SOX", 0),
]
TW_IDX = [("加權指數", "^TWII", 0)]
EN = {
    "道瓊工業": "Dow Jones",
    "標普500": "S&P 500",
    "那斯達克": "Nasdaq",
    "費城半導體": "PHLX Semiconductor",
    "加權指數": "TAIEX",
    "台積電": "TSMC",
    "聯發科": "MediaTek",
    "鴻海": "Hon Hai",
    "台達電": "Delta Electronics",
    "台積電ADR": "TSMC ADR",
    "輝達": "Nvidia",
    "蘋果": "Apple",
    "微軟": "Microsoft",
    "亞馬遜": "Amazon",
    "博通": "Broadcom",
    "特斯拉": "Tesla",
    "外資": "Foreign investors",
    "投信": "Investment trusts",
    "自營商": "Dealers",
    "合計": "Total",
    "頭條": "Top Stories",
    "美股": "US Stocks",
    "台股": "Taiwan Stocks",
}


def bi(zh, en=None):
    """中文＋英文小字（英文另起一行）"""
    en = en or EN.get(zh) or next((v for k, v in EN.items() if zh.startswith(k)), "")
    return f'{zh}<span class="en">{html.escape(en)}</span>' if en and en != zh else zh


def th(*pairs):
    return (
        "<thead><tr>"
        + "".join(f"<th>{bi(z, e)}</th>" for z, e in pairs)
        + "</tr></thead>"
    )


NEWS = [("頭條", ["headline"]), ("美股", ["us_stock"]), ("台股", ["tw_stock"])]


def cls(v):
    return "pos" if v > 0 else "neg" if v < 0 else ""


def pc(c, base):
    if not base:
        return "<td>－</td>"
    v = (c / base - 1) * 100
    return f'<td class="{cls(v)}">{v:+.2f}%</td>'


def freshen(D, tickers):
    """Yahoo 日線最新一天常缺（NaN）→ 用小時線補上最近一個交易日收盤，避免各列日期不一致。"""
    try:
        raw = M.yf.download(
            tickers, period="5d", interval="1h", progress=False, auto_adjust=False
        )["Close"]
        days = raw.index.tz_convert("America/New_York").date
        for t in tickers:
            if t not in D or t not in raw:
                continue
            c = raw[t].groupby(days).last().dropna()
            if not len(c):
                continue
            nd, nc = c.index[-1], float(c.iloc[-1])
            d, oc, p, w, m, y, *rest = D[t]
            if nd <= d:
                continue
            if nd.isocalendar()[1] != d.isocalendar()[1]:
                w = oc
            if nd.month != d.month:
                m = oc
            if nd.year != d.year:
                y = oc
            D[t] = (nd, nc, oc, w, m, y, *rest)
    except Exception as e:
        M.log(f"yifang freshen fail {str(e)[:80]}")


def table(spec, D):
    tr, facts = "", []
    for name, t, dec in spec:
        if t not in D:
            continue
        d, c, p, w, m, y, *_ = D[t]
        chg, pct = c - p, (c / p - 1) * 100
        tr += (
            f'<tr><td class="l">{bi(name)}</td><td>{d.month}/{d.day}</td><td>{c:,.{dec}f}</td>'
            f'<td class="{cls(chg)}">{chg:+,.{dec}f}</td><td class="{cls(pct)}"><span class="chip {cls(pct)}">{pct:+.2f}%</span></td>'
            f"{pc(c, w)}{pc(c, m)}{pc(c, y)}</tr>"
        )
        facts.append(
            f"{name} {d.month}/{d.day} 收 {c:,.{dec}f}，{chg:+,.{dec}f}（{pct:+.2f}%）"
        )
    hd = th(
        ("項目", "Item"),
        ("日期", "Date"),
        ("收盤", "Close"),
        ("漲跌", "Chg"),
        ("漲跌%", "Chg%"),
        ("本週", "WTD"),
        ("本月", "MTD"),
        ("今年", "YTD"),
    )
    return f'<div class="tw"><table>{hd}<tbody>{tr}</tbody></table></div>', facts


def flows_html(today):
    fd, flows = M.twse_flows(today)
    if not fd:
        return "", []
    tr = ""
    for n, *xs in flows:
        tr += (
            ('<tr class="b">' if n == "合計" else "<tr>")
            + f'<td class="l">{bi(n)}</td>'
            + "".join(
                f'<td class="{cls(x)}">{x:+,.0f}</td>'
                if x is not None
                else "<td>－</td>"
                for x in xs
            )
            + "</tr>"
        )
    h = (
        f'<h3>{bi(f"三大法人買賣超（{fd.month}/{fd.day}，億元）", "Institutional net buy/sell (NT$100 million)")}</h3><div class="tw"><table>'
        + th(
            ("法人", "Investor"),
            ("當日", "Day"),
            ("本週", "WTD"),
            ("本月", "MTD"),
            ("今年", "YTD"),
        )
        + f"<tbody>{tr}</tbody></table></div>"
    )
    fact = f"三大法人 {fd.month}/{fd.day}：" + "、".join(
        f"{n}{(v or 0):+,.0f}億元" for n, v, *_ in flows
    )
    return h, [fact]


def movers(use_llm):
    """回傳 (台股變動個股html, 美股變動個股html)"""
    raw = M.movers_html(use_llm=use_llm)
    raw = re.sub(r"<style>.*?</style>", "", raw, flags=re.S)
    parts = re.split(r'(?=<p class="i">（五）)', raw)
    tw = us = ""
    for p in parts:
        m = re.search(r'<p class="i">（[四五]）(.*?)</p>(<table>.*</table>)', p, re.S)
        if not m:
            continue
        usq = "美股" in m.group(1)
        dm = re.search(r"（(\d+/\d+)", m.group(1))
        ttl = bi(
            f"{'美股' if usq else '台股'}重要變動個股（{dm.group(1) if dm else ''}）",
            "Top US movers among large caps (turnover in US$ billion)"
            if usq
            else "Top Taiwan movers among the 100 most-traded stocks",
        )
        tb = re.sub(
            r"<thead>.*?</thead>",
            th(
                ("個股", "Stock"),
                ("收盤", "Close"),
                ("漲跌%", "Chg%"),
                ("成交值", "Turnover"),
                ("變動說明", "Reason"),
            ),
            m.group(2),
            flags=re.S,
        )
        tb = re.sub(r"<colgroup>.*?</colgroup>", "", tb, flags=re.S)
        h = f'<h3>{ttl}</h3><div class="tw mv">{tb}</div>'
        if usq:
            us = h
        else:
            tw = h
    if use_llm:
        tw, us = why_en(tw), why_en(us)
    return tw, us


def why_en(h):
    """變動說明欄加英文（一次免費模型呼叫，失敗則只留中文）"""
    cells = [
        c
        for c in re.findall(r'<td class="l why">(.*?)</td>', h, re.S)
        if c.strip() not in ("－", "")
    ]
    if not cells:
        return h
    try:
        from free_llm import chat

        raw = chat(
            "把以下每一句個股漲跌原因翻成簡單易懂的英文，數字與公司名照原文，不加原文沒有的資訊。"
            '只輸出 JSON：{"1":"...","2":"..."}，不要其他文字。\n\n'
            + "\n".join(f"{i + 1}. {html.unescape(c)}" for i, c in enumerate(cells))
        )
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as e:
        M.log(f"yifang why translate fail {str(e)[:80]}")
        return h
    for i, c in enumerate(cells):
        e = j.get(str(i + 1))
        if e:
            h = h.replace(
                f'<td class="l why">{c}</td>',
                f'<td class="l why">{c}<span class="en">{html.escape(str(e))}</span></td>',
                1,
            )
    return h


def llm_points(facts_us, facts_tw):
    from free_llm import chat

    prompt = f"""你是台灣銀行財富管理部的市場分析師，替主管寫每日市場重點。
以下是已核對的最新數據（只能引用這些數字，不可自行編造其他數字）：
【美股】
{chr(10).join(facts_us)}
【台股】
{chr(10).join(facts_tw)}

請上網查今天（{dt.date.today():%Y-%m-%d}）相關新聞，找出漲跌原因，輸出 JSON（不要任何其他文字）：
{{"us":[{{"zh":"...","en":"...","zh_more":"...","en_more":"..."}}],"tw":[{{"zh":"...","en":"...","zh_more":"...","en_more":"..."}}]}}
- us：3點美股最近一個交易日重點；tw：3點台股最近一個交易日重點與今日觀察。
- 每點說明「發生什麼＋原因」，zh 用繁體中文、台灣用語，不超過70字；en 用簡單易懂的英文，意思與 zh 相同。
- zh_more：這一點的內文，2到3句補充背景、對市場的影響與後續觀察，不重複 zh 的句子，不超過150字；en_more 用簡單易懂的英文，意思與 zh_more 相同。
- 漲跌方向與幅度一律以上列數據為準；原因要有新聞根據，查不到就只描述數據，不要猜。"""
    try:
        raw = chat(prompt, web=True)
    except Exception as e:
        M.log(f"yifang web LLM fail → headlines：{str(e)[:80]}")
        heads = M.news_headlines("0840")
        raw = chat(
            prompt.replace(
                "請上網查今天", "以下是今天的新聞標題，請據此找出今天"
            ).replace(
                "，輸出 JSON",
                "：\n" + "\n".join(f"- {h}" for h in heads) + "\n\n輸出 JSON",
                1,
            )
        )
    try:
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception:  # 免費模型偶爾回壞掉的 JSON → 請它重排一次
        raw = chat("把下列內容修正成合法 JSON，只輸出 JSON，不改文字內容：\n" + raw)
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    ok = lambda L: [x for x in L if isinstance(x, dict) and x.get("zh")][:4]
    return ok(j.get("us", [])), ok(j.get("tw", []))


def points_html(pts):
    # 中英對照：每則獨立段落，中文一段、英文另起一段（不用列點）
    # 2026-12-26 用戶「點選要打開內文」：有內文(zh_more)的重點做成可展開列，點選就地展開
    out = ""
    for p in pts:
        head = f'<p>{html.escape(p["zh"])}</p>' + (
            f'<p class="en">{html.escape(p["en"])}</p>' if p.get("en") else ""
        )
        if p.get("zh_more"):
            more = f'<p>{html.escape(str(p["zh_more"]))}</p>' + (
                f'<p class="en">{html.escape(str(p["en_more"]))}</p>'
                if p.get("en_more")
                else ""
            )
            out += f'<details class="pt"><summary>{head}</summary><div class="more">{more}</div></details>'
        else:
            out += f'<div class="pt">{head}</div>'
    return out


def news_html(per=5, use_llm=True):
    import time

    now, seen, groups = time.time(), set(), []
    for cat, codes in NEWS:
        pool = []
        for c in codes:
            pool += M._cnyes(c)
        pool.sort(key=lambda x: -x.get("publishAt", 0))
        picked = []
        for x in pool:
            if x["newsId"] in seen or now - x.get("publishAt", 0) > 30 * 3600:
                continue
            title = M._clean(x.get("title"))
            if re.search(r"專欄|直播|影音|贊助|廣編|盤中速報|盤前速報", title):
                continue
            pts = [
                p.strip() for p in M._clean(x.get("summary")).split("\n") if p.strip()
            ]
            if not pts:
                body = M._clean(x.get("content"))[:160]
                pts = [body] if len(body) >= 30 else []
            if not pts:
                continue
            seen.add(x["newsId"])
            picked.append(
                dict(
                    id=str(x["newsId"]),
                    title=title,
                    body="".join(
                        q if q.endswith(("。", "！", "？")) else q + "。" for q in pts
                    )[:260],
                    when=dt.datetime.fromtimestamp(x["publishAt"]),
                )
            )
            if len(picked) >= per:
                break
        if picked:
            groups.append((cat, picked))
    if not groups:
        return "<p>新聞暫無法取得。 News is not available now.</p>"
    E = M._translate([x for _, g in groups for x in g]) if use_llm else {}
    out = ""
    for cat, g in groups:
        out += f"<h3>{bi(cat)}</h3>"
        for x in g:
            e = {
                k: html.unescape(v)
                for k, v in E.get(x["id"], {}).items()
                if isinstance(v, str)
            }
            w = x["when"]
            out += (
                f'<details><summary><span class="t">{w.month}/{w.day} {w:%H:%M}</span><span>{html.escape(x["title"])}'
                + (
                    f'<span class="en">{html.escape(e["t"])}</span>'
                    if e.get("t")
                    else ""
                )
                + f'</span></summary><div class="nb"><p>{html.escape(x["body"])}</p>'
                + (f'<p class="en">{html.escape(e["b"])}</p>' if e.get("b") else "")
                + f'<a class="src" href="https://news.cnyes.com/news/id/{x["id"]}" target="_blank" rel="noopener">鉅亨網原文 Original article</a></div></details>'
            )
    return out


CSS = """
:root{--bg:#f3f5f9;--card:#fff;--ink:#1c2733;--sub:#5b6776;--line:#e6eaf1;--soft:#f6f8fc;--navy:#3A568C;--navy2:#24365c;--up:#C00000;--dn:#00803C;--upbg:#fdecec;--dnbg:#e4f3ea}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.7 -apple-system,"PingFang TC",sans-serif;-webkit-text-size-adjust:100%}
.hero{background:linear-gradient(90deg,#1f3054 0%,#3A568C 58%,#5a7dc0 100%);color:#fff;padding:14px 24px 12px;position:sticky;top:0;z-index:5;box-shadow:0 2px 10px rgba(28,39,51,.12)}
.hero .in{max-width:1280px;margin:0 auto;display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:8px 16px}
h1{font-size:34px;line-height:1.25;letter-spacing:.14em;margin:0;font-weight:600;color:#fff}
h1 small{display:block;font-size:15px;letter-spacing:.32em;font-weight:400;opacity:.78;text-transform:uppercase;margin-top:2px}
.hero .d{font-size:15px;line-height:1.5;opacity:.9;text-align:right}
main{max-width:1280px;margin:16px auto 0;padding:0 24px 56px}
.chip{display:inline-block;padding:0 9px;border-radius:999px;font-weight:600;line-height:1.6}
.chip.pos{background:var(--upbg)}.chip.neg{background:var(--dnbg)}
nav{display:flex;gap:6px;padding:6px;margin-bottom:14px;position:sticky;top:calc(var(--hh,96px) + 8px);z-index:2;background:rgba(255,255,255,.88);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);border-radius:14px;box-shadow:0 2px 12px rgba(28,39,51,.08)}
nav a{flex:1;text-align:center;padding:8px 0;border-radius:10px;color:var(--navy);text-decoration:none;font-size:17px;font-weight:600;transition:background .15s,color .15s}
nav a:hover{background:#e9eef8}
nav a.on{background:var(--navy);color:#fff}
nav a.on .en{color:#d5dff3}
section{background:var(--card);border-radius:16px;padding:20px 22px 22px;margin-bottom:16px;scroll-margin-top:calc(var(--hh,96px) + 84px);box-shadow:0 2px 14px rgba(28,39,51,.05);counter-reset:pt}
h2{font-size:20px;margin:0 0 12px;padding-bottom:10px;color:var(--navy2);font-weight:600;border-bottom:1px solid var(--line);display:flex;align-items:baseline}
h2::before{content:"";flex:none;align-self:center;width:5px;height:20px;border-radius:3px;margin-right:10px;background:linear-gradient(var(--navy),#8aa5dc)}
h3{font-size:17px;margin:24px 0 8px;font-weight:600;color:var(--navy2)}
.tw{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font-size:16px;font-variant-numeric:tabular-nums}
th,td{padding:9px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--sub);font-size:15px;line-height:1.4;border-bottom:2px solid var(--line);vertical-align:bottom}
td.l,th:first-child{text-align:left}
td.l:first-child{font-weight:600}
tbody tr{transition:background .12s}
tbody tr:hover{background:var(--soft)}
tbody tr:last-child td{border-bottom:none}
.mv td:last-child{white-space:normal;text-align:left;min-width:14em;font-size:15px;line-height:1.5;color:var(--sub);font-weight:400}
.mv th:last-child{text-align:left}
tr.b td{font-weight:600;background:var(--soft)}
.pos{color:var(--up)}.neg{color:var(--dn)}
.pt{position:relative;padding:10px 12px 10px 46px;border-radius:10px;margin-bottom:2px;cursor:pointer;transition:background .15s}
.pt::before{counter-increment:pt;content:counter(pt);position:absolute;left:10px;top:12px;width:26px;height:26px;border-radius:50%;background:#e9eef8;color:var(--navy);font-size:15px;font-weight:600;line-height:26px;text-align:center}
.pt{border-bottom:none}.pt p{margin:0}
.pt summary{display:block;position:relative;padding-right:30px}
.pt summary::after{position:absolute;right:6px;top:2px}
.pt[open] summary::after{margin-top:13px}
.more{margin-top:8px;padding-top:8px;border-top:1px dashed #e3d59c}.more p+p{margin-top:2px}
.pt:last-of-type{margin-bottom:14px}
.pt:hover{background:var(--soft)}
.pt.on,.pt:active{background:#fff8dc}
details{border-bottom:1px solid var(--line);padding:10px;border-radius:10px;transition:background .15s}
details:hover{background:var(--soft)}
details[open]{background:#fff8dc;border-bottom-color:transparent}
summary{cursor:pointer;list-style:none;display:flex;gap:12px;align-items:flex-start}
summary::-webkit-details-marker{display:none}
summary>span:not(.t){flex:1;font-weight:500}
summary .t{flex:none;width:6.6em;text-align:center;margin-top:3px;border-radius:6px;background:#eaeff7;color:var(--sub);font-size:15px;line-height:1.6;font-variant-numeric:tabular-nums}
details[open] summary .t{background:#fff}
summary::after{content:"";flex:none;width:8px;height:8px;margin:8px 4px 0 0;border-right:2px solid #9aa6b6;border-bottom:2px solid #9aa6b6;transform:rotate(45deg);transition:transform .2s}
details[open] summary::after{transform:rotate(-135deg);margin-top:13px}
.nb{margin:8px 24px 2px calc(6.6em * 15 / 17 + 12px)}.nb p{margin:0 0 6px}
.src{font-size:15px;color:var(--navy);text-underline-offset:3px}
.en{color:var(--sub)}
span.en{display:block;font-size:15px;font-weight:400;line-height:1.45}
h2 span.en,nav span.en{display:inline;margin-left:8px;font-size:15px}
iframe.rel{display:block;width:100%;height:calc(100vh - var(--hh,96px) - 170px);min-height:560px;border:1px solid var(--line);border-radius:12px;margin-bottom:8px;background:#fff}
.tts{display:flex;gap:8px;margin:2px 0 10px;max-width:420px}
.tts button{flex:1;padding:6px 0;border:1px solid #d9dfe9;border-radius:999px;background:var(--card);color:var(--navy);font:inherit;font-size:15px;cursor:pointer;transition:background .15s,color .15s}
.tts button:hover{background:#e9eef8}
.tts button.on{background:var(--navy);color:#fff;border-color:var(--navy)}
@media(max-width:560px){.hero{padding:10px 16px 8px}h1{font-size:26px}h1 small{font-size:13px;line-height:1.4}section{scroll-margin-top:calc(var(--hh,80px) + 96px)}main{padding:0 12px 40px}
section{padding:16px 14px 18px}nav span.en{display:block;margin:0;font-size:13px}nav a{font-size:15px}.nb{margin-left:0;margin-right:0}
summary{flex-wrap:wrap;gap:4px 8px}summary>span:not(.t){flex-basis:100%;order:3}summary::after{margin-left:auto}}

"""

JS = """document.querySelectorAll('nav a').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();
document.getElementById(a.dataset.t).scrollIntoView({behavior:'smooth'})}));
/* 2026-12-26 用戶「鎖定不動」：報頭固定在頂端，導覽列貼在報頭下方 */
(function(){const h=document.querySelector('.hero');if(!h)return;const f=()=>document.documentElement.style.setProperty('--hh',h.offsetHeight+'px');f();addEventListener('resize',f)})();
(function(){const L=[...document.querySelectorAll('nav a')];if(!window.IntersectionObserver)return;
const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting)L.forEach(a=>a.classList.toggle('on',a.dataset.t===e.target.id))}),{rootMargin:'-30% 0px -60% 0px'});
document.querySelectorAll('section').forEach(s=>io.observe(s))})();
/* 2026-12-23 用戶「新聞網頁按了要會說話」：點新聞或市場重點即朗讀（瀏覽器內建語音，中文→英文） */
(function(){const S=window.speechSynthesis;if(!S)return;
function clr(){document.querySelectorAll('.tts button.on,.pt.on').forEach(b=>b.classList.remove('on'))}
let Q=[];
function say(list,mark){const busy=S.speaking||S.pending;S.cancel();clr();list=list.filter(x=>x[0]);if(!list.length)return;if(mark)mark.classList.add('on');
const go=()=>{Q=list.map((x,i)=>{const u=new SpeechSynthesisUtterance(x[0]);u.lang=x[1];u.rate=x[1]==='en-US'?0.9:1;
if(i===list.length-1)u.onend=()=>{if(mark)mark.classList.remove('on')};return u});S.resume();Q.forEach(u=>S.speak(u))};
if(busy)setTimeout(go,120);else go()}
function txt(d){const s=d.querySelector('summary>span:not(.t)');const e=s.querySelector('.en');
const zt=Array.from(s.childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent).join('');
const zb=d.querySelector('.nb p:not(.en)'),eb=d.querySelector('.nb p.en');
return{zh:[zt,zb?zb.textContent:''].filter(Boolean).join('。'),en:[e?e.textContent:'',eb?eb.textContent:''].filter(Boolean).join('. ')}}
document.querySelectorAll('#news details').forEach(d=>{const nb=d.querySelector('.nb');const bar=document.createElement('div');bar.className='tts';
bar.innerHTML='<button type="button" data-l="zh">中文朗讀</button><button type="button" data-l="en">英文朗讀</button><button type="button" data-l="stop">停止朗讀</button>';
nb.insertBefore(bar,nb.firstChild);
bar.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;const t=txt(d);
if(b.dataset.l==='stop'){S.cancel();clr()}else if(b.dataset.l==='zh')say([[t.zh,'zh-TW']],b);else say([[t.en,'en-US']],b)});
d.querySelector('summary').addEventListener('click',()=>{if(!d.open){document.querySelectorAll('details[open]').forEach(o=>{if(o!==d)o.open=false});
const t=txt(d);say([[t.zh,'zh-TW'],[t.en,'en-US']])}else{S.cancel();clr()}})});
function ptx(p){const g=q=>Array.from(p.querySelectorAll(q)).map(x=>x.textContent).join(' ');return[[g('p:not(.en)'),'zh-TW'],[g('p.en'),'en-US']]}
document.querySelectorAll('.pt').forEach(p=>{if(p.tagName==='DETAILS'){p.querySelector('summary').addEventListener('click',()=>{if(!p.open){document.querySelectorAll('details[open]').forEach(o=>{if(o!==p)o.open=false});say(ptx(p))}
else{S.cancel();clr()}})}
else p.addEventListener('click',()=>{if(p.classList.contains('on')){S.cancel();clr();return}say(ptx(p),p)})});
window.addEventListener('pagehide',()=>S.cancel())})();"""


def build(use_llm=True):
    now = dt.datetime.now()
    today = now.date()
    D = M.fetch([M.STOCKS, M.SHARES, M.SHARES_US])
    if "^TWII" not in D:
        raise RuntimeError("yfinance 無台股資料")
    freshen(D, [t for _, t, _ in US_IDX] + [t for _, t, _ in M.SHARES_US])
    us_t, f_us = table(US_IDX, D)
    us_s, f_us2 = table([(n, t, 2) for n, t, _ in M.SHARES_US], D)
    tw_t, f_tw = table(TW_IDX, D)
    tw_s, f_tw2 = table(M.SHARES, D)
    fl, f_fl = flows_html(today)
    mv_tw, mv_us = movers(use_llm)
    p_us = p_tw = []
    if use_llm:
        try:
            p_us, p_tw = llm_points(f_us + f_us2, f_tw + f_tw2 + f_fl)
        except Exception as e:
            M.log(f"yifang LLM fail {e}")
    H = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>宜芳日報 {today:%Y-%m-%d}</title><style>{CSS}</style></head><body>
<div class="hero"><div class="in"><h1>宜芳日報<small>Yifang Daily</small></h1><div class="d">{M.roc(today)}<br>{now:%H:%M} 更新 Updated</div></div></div><main>
<nav><a href="javascript:void(0)" data-t="us" class="on">{bi("美股市場", "US Market")}</a><a href="javascript:void(0)" data-t="tw">{bi("台股市場", "Taiwan Market")}</a><a href="javascript:void(0)" data-t="news">{bi("新聞頭條", "Headlines")}</a><a href="javascript:void(0)" data-t="rel">{bi("市場關聯", "Relation Maps")}</a></nav>
<section id="us"><h2>{bi("美股市場", "US Market")}</h2>{points_html(p_us)}{us_t}<h3>{bi("權值股", "Large caps")}</h3>{us_s}{mv_us}</section>
<section id="tw"><h2>{bi("台股市場", "Taiwan Market")}</h2>{points_html(p_tw)}{tw_t}<h3>{bi("權值股", "Large caps")}</h3>{tw_s}{fl}{mv_tw}</section>
<section id="news"><h2>{bi("新聞頭條", "Headlines")}</h2>{news_html(use_llm=use_llm)}</section>
{REL}
</main><script>{JS}</script></body></html>"""
    os.makedirs(M.OUTDIR, exist_ok=True)
    out = os.path.join(M.OUTDIR, f"宜芳日報_{today:%Y-%m-%d}.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(H)
    # 2026-12-23 用戶「網址固定」：固定檔名永遠是最新一期，日期檔留作存檔
    fixed = os.path.join(M.OUTDIR, "宜芳日報.html")
    # 2026-12-25：固定檔被 iCloud/Safari 鎖住時直接寫會 EDEADLK → 先寫暫存再換檔；失敗不擋發布
    try:
        tmp = fixed + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(H)
        os.replace(tmp, fixed)
    except OSError as e:
        M.log(f"yifang fixed copy fail {str(e)[:80]}")
        fixed = out
    publish(H, today)
    return fixed


# 2026-12-28 用戶「宜芳日報 與市場關聯圖整合」：第四分頁內嵌市場關聯圖公開站（每日本機排程更新，五張圖自帶切換列）
REL_URL = "https://iriswen518-alt.github.io/market-map/"
REL = (
    f'<section id="rel"><h2>{bi("市場關聯", "Relation Maps")}</h2>'
    f'<iframe class="rel" src="{REL_URL}" title="市場關聯圖" loading="lazy"></iframe>'
    f'<a class="src" href="{REL_URL}" target="_blank" rel="noopener">另開視窗 Open in a new window</a></section>'
)

REPO = os.environ.get("YIFANG_REPO") or os.path.expanduser("~/yifang-daily")  # GitHub Pages：https://iriswen518-alt.github.io/yifang-daily/


def publish(H, today):
    """2026-12-23 用戶「github」：推上 GitHub Pages 固定網址（只含公開市場資料）。失敗只記 log。"""
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return
    try:
        run = lambda *c: subprocess.run(
            ["git", "-C", REPO, *c], capture_output=True, text=True, timeout=120
        )
        # 2026-12-25 雲端每日 07:00 也會推 → 本機手動跑前先跟上遠端，避免 push 被拒
        if not run("status", "--porcelain").stdout.strip():
            run("pull", "--ff-only", "origin", "main")
        with open(os.path.join(REPO, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(H)
        run("add", "-A")
        if run("commit", "-m", f"宜芳日報 {today:%Y-%m-%d}").returncode == 0:
            r = run("push", "origin", "main")
            M.log(
                f"yifang publish {'ok' if r.returncode == 0 else 'FAIL ' + r.stderr[-120:]}"
            )
    except Exception as e:
        M.log(f"yifang publish fail {str(e)[:80]}")


if __name__ == "__main__":
    a = sys.argv[1:]
    out = build(use_llm="--no-llm" not in a)
    M.log(f"ok {out}")
    print(out)
    if "--open" in a:
        subprocess.run(
            [sys.executable, os.path.expanduser("~/scripts/open_fresh.py"), out]
        )
