"""宜芳日報共用市場資料函式（由 sync_yifang_cloud.py 自動產生，勿手改）。"""
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import pandas as pd
import yfinance as yf


OUTDIR = os.path.expanduser(
    "~/Desktop/工作/市場快報"
)


LOG = os.path.expanduser("~/scripts/logs/market_daily_pdf.log")


STOCKS = [
    ("台股加權指數", "^TWII", 2),
    ("美股道瓊", "^DJI", 2),
    ("美股標普500", "^GSPC", 2),
    ("美股那斯達克", "^IXIC", 2),
    ("費城半導體", "^SOX", 2),
    ("日經225", "^N225", 2),
    ("韓國KOSPI", "^KS11", 2),
    ("香港恒生", "^HSI", 2),
    ("上證綜合", "000001.SS", 2),
    ("德國DAX", "^GDAXI", 2),
    ("歐洲STOXX 600", "^STOXX", 2),
]


SHARES = [
    ("台積電", "2330.TW", 0),
    ("聯發科", "2454.TW", 0),
    ("鴻海", "2317.TW", 1),
    ("台達電", "2308.TW", 0),
]


SHARES_US = [  # 2026-11-18：美股個股另列（用戶：輝達應該是美股）
    ("台積電ADR", "TSM", 2),
    ("輝達", "NVDA", 2),
    ("蘋果", "AAPL", 2),
    ("微軟", "MSFT", 2),
    ("Alphabet", "GOOGL", 2),
    ("亞馬遜", "AMZN", 2),
    ("博通", "AVGO", 2),
    ("Meta", "META", 2),
    ("特斯拉", "TSLA", 2),
]


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{dt.datetime.now():%F %T} {msg}\n")


def roc(d):
    return f"{d.year - 1911}年{d.month}月{d.day}日"


def fetch(groups, asof=None):
    tickers = [t for g in groups for _, t, *_ in g]
    start = dt.date(dt.date.today().year - 1, 11, 1)  # 涵蓋去年底＋近一月
    df = yf.download(tickers, start=start, progress=False, auto_adjust=False)["Close"]
    out = {}
    for t in tickers:
        if t not in df:
            continue
        s = df[t].dropna()
        if t == "^TWII":
            s = twii_patch(s)
        if os.environ.get("TW_PREV_CLOSE") and (
            t == "^TWII" or t.endswith((".TW", ".TWO"))
        ):
            s = s[
                [x.date() < dt.date.today() for x in s.index]
            ]  # 開盤後重產早盤版：台股只用昨收
        if asof:
            s = s[[x.date() <= asof for x in s.index]]
        if len(s) < 2:
            continue
        d = s.index[-1].date()

        def ref(target):
            r = s[[x.date() <= target for x in s.index]]
            return float(r.iloc[-1]) if len(r) else None
        # (日期, 收盤, 前收, 週基準(上週末), 月基準(上月底), 年基準(去年底))
        out[t] = (
            d,
            float(s.iloc[-1]),
            float(s.iloc[-2]),
            ref(d - dt.timedelta(days=d.weekday() + 1)),
            ref(d.replace(day=1) - dt.timedelta(days=1)),
            ref(dt.date(d.year - 1, 12, 31)),
            ref(d.replace(day=1) - dt.timedelta(days=1)),  # 上月底（月報本月迄今用）
        )
    return out


def twii_patch(s):
    """Yahoo 常缺當日 ^TWII 收盤 → 用證交所 FMTQIK 補最近交易日。"""
    try:
        t = dt.date.today()
        j = json.load(
            urllib.request.urlopen(
                f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={t:%Y%m%d}&response=json",
                timeout=20,
            )
        )
        for r in j.get("data", []):
            y, m, d = map(int, r[0].split("/"))
            day = dt.date(y + 1911, m, d)
            if day > s.index[-1].date():
                s.loc[pd.Timestamp(day)] = float(r[4].replace(",", ""))
    except Exception as e:
        log(f"FMTQIK fail {e}")
    return s


def sign(v, dec, pct=False, unit=""):
    txt = f"{v:+,.{dec}f}{unit}"
    if abs(v) < 10 ** (-dec) / 2:
        return f"{0:.{dec}f}{unit}"
    cls = "pos" if v > 0 else "neg"
    return f'<span class="{cls}">{txt}</span>'


def _bfi(q):
    """BFI82U 查詢 → (統計截止日, {項目: 億元})；失敗回 (None, {})。"""
    url = f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?{q}&response=json"
    j = {}
    for k in range(3):  # 證交所連續查詢易被限流 → 間隔重試
        try:
            time.sleep(0.6 + 2 * k)
            j = json.load(urllib.request.urlopen(url, timeout=20))
            if j.get("stat") == "OK":
                break
        except Exception as e:
            log(f"BFI82U {q} try{k} fail {e}")
    if j.get("stat") != "OK" or not j.get("data"):
        return None, {}
    m = re.findall(r"(\d+)年(\d+)月(\d+)日", j.get("title", ""))
    end = dt.date(int(m[-1][0]) + 1911, int(m[-1][1]), int(m[-1][2])) if m else None
    return end, {r[0]: int(r[3].replace(",", "")) / 1e8 for r in j["data"]}


def _four(v):
    return [
        v.get("外資及陸資(不含外資自營商)", 0) + v.get("外資自營商", 0),
        v.get("投信", 0),
        v.get("自營商(自行買賣)", 0) + v.get("自營商(避險)", 0),
        v.get("合計", 0),
    ]


def twse_flows(today):
    """回傳 (日期, rows)；rows=(名稱, 當日, 本週累計, 本月累計, 今年累計)，單位億元。
    週／月彙總若尚未含當日（證交所彙總表常晚一天），自動補當日。"""
    for back in range(0, 8):
        d = today - dt.timedelta(days=back)
        if d.weekday() >= 5:
            continue
        end, v = _bfi(f"type=day&dayDate={d:%Y%m%d}")
        if not v:
            continue
        day = _four(v)

        def agg(q, need_from):
            e, w = _bfi(q)
            x = _four(w) if w else [0.0] * 4
            if e is None or e < d:  # 彙總未含當日 → 補上
                if e is None and w:
                    return None
                if e is None or e >= need_from:
                    x = [a + b for a, b in zip(x, day)]
                else:
                    x = day[:]
            return x

        wk = agg(f"type=week&weekDate={d:%Y%m%d}", d - dt.timedelta(days=d.weekday()))
        mo = agg(f"type=month&monthDate={d:%Y%m%d}", d.replace(day=1))
        yr = None
        if mo is not None:
            yr = mo[:]
            for mm in range(1, d.month):
                e, w = _bfi(f"type=month&monthDate={d.year}{mm:02d}01")
                if not w:
                    yr = None
                    break
                yr = [a + b for a, b in zip(yr, _four(w))]
        names = ["外資及陸資", "投信", "自營商", "合計"]
        return d, [
            (n, day[i], wk and wk[i], mo and mo[i], yr and yr[i])
            for i, n in enumerate(names)
        ]
    return None, []


def news_headlines(slot, per=8):
    """Google 新聞 RSS 近一日標題（免費、無金鑰），給無聯網模型當原因依據。"""
    import urllib.parse

    qs = [
        "台股 收盤",
        "台股 外資 賣超",
        "美股 收盤",
        "美債 殖利率",
        "新台幣 匯率",
        "亞股 日股 韓股",
    ]
    if slot == "0840":
        qs = [
            "美股 收盤",
            "美股 道瓊 那斯達克",
            "美債 殖利率",
            "台股 盤前",
            "國際油價 金價",
            "美元 匯率",
        ]
    out, seen = [], set()
    for q in qs:
        try:
            url = (
                "https://news.google.com/rss/search?q="
                + urllib.parse.quote(q + " when:1d")
                + "&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            t = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        except Exception as e:
            log(f"news rss fail {q} {e}")
            continue
        for title in re.findall(r"<item><title>(.*?)</title>", t)[:per]:
            title = html.unescape(title).strip()
            if title[:20] not in seen:
                seen.add(title[:20])
                out.append(title)
    return out[:40]


FIX_ZH = [
    ("Foreign Direct Investment", "外人直接投資"),
    ("Balance of Payments", "國際收支"),
    ("w/o ", "截至"),
]


def fix_zh(t):
    for a, b in FIX_ZH:
        t = t.replace(a, b)
    return t


def _cnyes(cat, limit=30):
    cpath = os.path.expanduser("~/scripts/data/cnyes_cache.json")
    try:
        cache = json.load(open(cpath))
    except Exception:
        cache = {}
    for i in range(3):
        try:
            req = urllib.request.Request(
                f"https://api.cnyes.com/media/api/v1/newslist/category/{cat}?limit={limit}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            d = json.loads(urllib.request.urlopen(req, timeout=30).read())["items"][
                "data"
            ]
            cache[cat] = {"date": dt.date.today().isoformat(), "data": d}
            try:
                json.dump(cache, open(cpath, "w"), ensure_ascii=False)
            except Exception:
                pass
            return d
        except Exception as e:
            log(f"cnyes fail {cat} try{i + 1} {e}")
            time.sleep(5 * (i + 1))
    c = cache.get(cat, {})
    if c.get("date") == dt.date.today().isoformat():  # 失敗用今天稍早抓到的
        log(f"cnyes use cache {cat}")
        return c["data"]
    return []


def _clean(t):
    t = html.unescape(html.unescape(t or ""))
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"[ \t\u3000]+", " ", t).strip()


def _translate(items):
    """items: [{id, title, body}] → {id: {"t": en_title, "b": en_body}}；Gemini 一次，失敗改 Groq 分批。"""
    from free_llm import chat, _gemini

    out = {}

    def ask(batch, gem=True):
        lst = "\n\n".join(
            f"[{x['id']}]\n標題：{x['title']}\n內文：{x['body']}" for x in batch
        )
        raw = ((lambda q: _gemini(q, None)) if gem else chat)(
            "把以下財經新聞的標題與內文翻成英文，用簡單易懂的英文（給學英文的讀者），"
            "數字、公司名、指數名照原文，主詞要正確（例如「美股重挫拖累台股跌逾1000點」是台股跌1000點），不要加原文沒有的資訊。慣用譯法：國安基金=National Stabilization Fund，掩護性買權=covered call，台指期=TAIEX futures，櫃買指數=OTC index。"
            '只輸出 JSON：{"id":{"t":"英文標題","b":"英文內文"}}，不要其他文字。\n\n'
            + lst
        )
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        for k, v in j.items():
            if isinstance(v, dict) and v.get("b"):
                out[str(k).strip("[]")] = v

    try:
        ask(items)
    except Exception as e:
        log(f"news translate one-shot fail {str(e)[:80]}")
    left = [x for x in items if x["id"] not in out]
    for i in range(0, len(left), 4):
        try:
            ask(left[i : i + 4], gem=False)
        except Exception as e:
            log(f"news translate batch fail {str(e)[:80]}")
    return out


US_MOVERS = {
    "AAPL": "蘋果",
    "MSFT": "微軟",
    "NVDA": "輝達",
    "GOOGL": "Alphabet",
    "AMZN": "亞馬遜",
    "META": "Meta",
    "TSLA": "特斯拉",
    "AVGO": "博通",
    "TSM": "台積電ADR",
    "BRK-B": "波克夏",
    "JPM": "摩根大通",
    "LLY": "禮來",
    "V": "Visa",
    "MA": "萬事達卡",
    "WMT": "沃爾瑪",
    "XOM": "埃克森美孚",
    "UNH": "聯合健康",
    "ORCL": "甲骨文",
    "COST": "好市多",
    "NFLX": "網飛",
    "HD": "家得寶",
    "PG": "寶僑",
    "JNJ": "嬌生",
    "BAC": "美國銀行",
    "ABBV": "艾伯維",
    "KO": "可口可樂",
    "AMD": "超微",
    "CRM": "Salesforce",
    "PLTR": "Palantir",
    "ASML": "艾司摩爾",
    "MU": "美光",
    "INTC": "英特爾",
    "QCOM": "高通",
    "ARM": "安謀",
    "SMCI": "美超微",
    "CSCO": "思科",
    "ADBE": "Adobe",
    "IBM": "IBM",
    "GS": "高盛",
    "MS": "摩根士丹利",
    "CVX": "雪佛龍",
    "DIS": "迪士尼",
    "UBER": "Uber",
    "COIN": "Coinbase",
    "MSTR": "Strategy",
    "ANET": "Arista",
    "DELL": "戴爾",
    "CRWV": "CoreWeave",
    "AMAT": "應用材料",
    "LRCX": "科林研發",
    "KLAC": "科磊",
    "TXN": "德州儀器",
    "BA": "波音",
    "CAT": "開拓重工",
}


def _mv_rows(rows, why=None):
    why = why or {}
    return "".join(
        f'<tr><td class="l">{html.escape(n)}（{c}）</td><td>{cl:,.2f}</td><td>{sign(pc, 2)}</td><td>{tv}</td>'
        f'<td class="l why">{html.escape(why.get(c, "") or "－")}</td></tr>'
        for n, c, cl, pc, tv in rows
    )


def _mv_news(name, code, us=False, per=5):
    import urllib.parse

    q = (
        f"{code} stock when:2d" if us else f"{name} 股價 when:2d"
    )  # 美股中文新聞少 → 抓英文標題
    loc = "&hl=en-US&gl=US&ceid=US:en" if us else "&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    try:
        url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + loc
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        t = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    except Exception as e:
        log(f"mv news fail {name} {e}")
        return []
    return [
        re.sub(r"\s+[-–]\s+[^-–]+$", "", html.unescape(x)).strip()
        for x in re.findall(r"<item><title>(.*?)</title>", t)[:per]
    ]


def movers_why(rows, us=False, use_llm=True):
    """rows: [(name, code, close, pct, tv)] → {code: 說明}"""
    heads = {}
    for n, c, _, pc, _ in rows:
        heads[c] = _mv_news(n, c, us)
        time.sleep(1)
    out = {}
    if use_llm:
        from free_llm import chat

        rule = (
            "請只依上列新聞標題，對每一檔說明這次漲跌的主要原因（例如財報、營收、法說、題材、法人動向、漲停跌停、利多利空消息），"
            "英文標題請理解後用中文寫；繁體中文、台灣用語，每檔不超過22字，不要重複寫漲跌幅數字；"
            "標題提到的相關事件都可當原因（如族群同步漲跌停、供應鏈或客戶消息、法人或國家隊買賣超、財報與股價反應、分析師調整目標價）；只有標題完全無關時才寫空字串，不要編造標題沒有的事。只輸出 JSON 物件，key 用冒號前的代號，value 為說明字串。"
        )
        for tries in range(2):  # 第二輪：第一輪沒給的改問另一個模型
            need = [r for r in rows if not out.get(r[1])]
            if not need:
                break
            lst = "\n".join(
                f"- {c}：{n}，{'漲' if pc > 0 else '跌'}{abs(pc):.2f}%；新聞標題："
                + ("｜".join(heads[c]) or "無")
                for n, c, _, pc, _ in need
            )
            try:
                q = f"以下是{'美股' if us else '台股'}今日重要變動個股與相關新聞標題：\n{lst}\n\n{rule}"
                try:
                    raw = chat(q, web=bool(tries))
                except Exception:
                    if not tries:
                        raise
                    raw = chat(q)  # Gemini 搜尋額度用完（429）→ 不聯網再問一次
                j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
                for c, v in j.items():
                    if isinstance(v, str) and v.strip():
                        out[c.strip()] = fix_zh(
                            re.sub(r"\[\d+(,\s*\d+)*\]", "", v).strip()
                        ).replace("芯片", "晶片")
            except Exception as e:
                log(f"movers why LLM fail {str(e)[:80]}")
    return out


def movers_html(n=5, use_llm=True):
    th = (
        '<colgroup><col style="width:20%"><col style="width:11%"><col style="width:9%">'
        '<col style="width:8%"><col></colgroup>'
        "<thead><tr><th>個股</th><th>收盤</th><th>漲跌%</th><th>成交值</th><th>變動說明</th></tr></thead>"
    )
    out = "<style>td.why{white-space:normal;font-size:11pt;line-height:1.35}</style>"
    # 台股：證交所全部上市股（排除ETF／權證），取成交值前100大，漲跌幅前n／後n
    try:
        req = urllib.request.Request(
            "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        d = json.loads(urllib.request.urlopen(req, timeout=30).read())
        L = []
        for x in d:
            c = x["Code"]
            if not (len(c) == 4 and c.isdigit() and not c.startswith("0")):
                continue
            try:
                cl, ch, tv = (
                    float(x["ClosingPrice"]),
                    float(x["Change"]),
                    float(x["TradeValue"]),
                )
            except ValueError:
                continue
            if cl - ch <= 0:
                continue
            L.append((x["Name"], c, cl, ch / (cl - ch) * 100, tv))
        L = sorted(L, key=lambda r: -r[4])[:100]
        up = sorted(L, key=lambda r: -r[3])[:n]
        dn = sorted(L, key=lambda r: r[3])[:n]
        roc = d[0]["Date"]
        ds = f"{int(roc[3:5])}/{int(roc[5:])}"
        fmt_tv = lambda v: f"{v / 1e8:,.0f}億"
        R = [(a, b, c, e, fmt_tv(f)) for a, b, c, e, f in up + dn]
        out += (
            f'<p class="i">（四）台股重要變動個股（{ds}，成交值前100大中漲跌幅最大）</p>'
            f"<table>{th}<tbody>{_mv_rows(R, movers_why(R, False, use_llm))}</tbody></table>"
        )
    except Exception as e:
        log(f"tw movers fail {e}")
    # 美股：大型股清單最新一日漲跌，前n／後n
    try:
        tk = list(US_MOVERS)
        # Yahoo 日線最新一天常是 NaN（2026-11-17 實測）→ 用小時線每日最後一筆
        raw = yf.download(
            tk, period="10d", interval="1h", progress=False, auto_adjust=False
        )
        days = raw.index.tz_convert("America/New_York").date
        L, last_d = [], None
        for t in tk:
            try:
                c = raw["Close"][t].groupby(days).last().dropna()
                v = raw["Volume"][t].groupby(days).sum().reindex(c.index).fillna(0)
            except KeyError:
                continue
            if len(c) < 2:
                continue
            last_d = c.index[-1] if last_d is None or c.index[-1] > last_d else last_d
            L.append(
                (
                    US_MOVERS[t],
                    t,
                    float(c.iloc[-1]),
                    (float(c.iloc[-1]) / float(c.iloc[-2]) - 1) * 100,
                    f"{float(c.iloc[-1]) * float(v.iloc[-1]) / 1e9:,.1f}B",
                )
            )
        up = sorted(L, key=lambda r: -r[3])[:n]
        dn = sorted(L, key=lambda r: r[3])[:n]
        out += (
            f'<p class="i">（五）美股重要變動個股（{last_d.month}/{last_d.day}，大型股{len(L)}檔中漲跌幅最大；成交值單位十億美元）</p>'
            f"<table>{th}<tbody>{_mv_rows(up + dn, movers_why(up + dn, True, use_llm))}</tbody></table>"
        )
    except Exception as e:
        log(f"us movers fail {e}")
    return out
