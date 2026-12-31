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
    # 2026-12-28 用戶「英文為主」「對調」：英文在前當主行，中文小字在後
    # 2026-12-28 晚 用戶「只有market daily 用中英文 並且改成中文為主」：中文當主行，英文小字在後（class="en"）
    # 2026-12-28 夜 用戶「market 也都改為中文」→ 同夜「market daily 恢復英中文版」：恢復中文主行＋英文小字
    # 2026-12-28 夜 用戶「content should main in English」：內容英文為主行，中文小字在後（class="zh"）；選單只放中文
    return f'{html.escape(en)}<span class="zh">{zh}</span>' if en and en != zh else zh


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
                ("主要產品", "Main products"),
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
    tw, us = add_products(tw, use_llm), add_products(us, use_llm)
    return tw, us


PROD_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yifang_products.json")


def add_products(h, use_llm=True):
    """2026-12-28 用戶「個股新增該公司主要產品 欄位」：變動個股表在「變動說明」前加「主要產品」欄。
    來源＝Yahoo 公司簡介（英文）→ 免費模型只依簡介濃縮成中英各一句；存快取，同一檔只查一次。"""
    codes = list(dict.fromkeys(re.findall(r'<tr><td class="l">[^<]*（([^）<]+)）</td>', h)))
    if not codes:
        return h
    try:
        cache = json.load(open(PROD_CACHE, encoding="utf-8"))
    except Exception:
        cache = {}
    need = [c for c in codes if c not in cache]
    if need and use_llm:
        facts = {}
        for c in need:
            for t in [c + ".TW", c + ".TWO"] if c.isdigit() else [c]:
                try:
                    i = M.yf.Ticker(t).info
                    sm = i.get("longBusinessSummary")
                    if sm:
                        facts[c] = f"{i.get('industry', '')}. {sm[:600]}"
                        break
                except Exception:
                    pass
        if facts:
            try:
                from free_llm import chat

                raw = chat(
                    "以下是各公司的英文簡介。只根據簡介內容，寫出每家公司的主要產品或業務，不加簡介沒有的資訊。\n"
                    "en：簡單英文，不超過8個字；zh：繁體中文、台灣用語，不超過16字。\n"
                    '只輸出 JSON：{"代號":{"en":"...","zh":"..."}}，不要其他文字。\n\n'
                    + "\n".join(f"{c}: {v}" for c, v in facts.items())
                )
                j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
                for c, v in j.items():
                    if c in facts and isinstance(v, dict) and v.get("en") and v.get("zh"):
                        cache[c] = {"en": str(v["en"]), "zh": str(v["zh"])}
                with open(PROD_CACHE, "w", encoding="utf-8") as fh:
                    json.dump(cache, fh, ensure_ascii=False, indent=0)
            except Exception as e:
                M.log(f"yifang products fail {str(e)[:80]}")

    def cell(m):
        v = cache.get(m.group(2))
        td = (
            f'<td class="l prod">{html.escape(v["en"])}<span class="zh">{html.escape(v["zh"])}</span></td>'
            if v
            else '<td class="l prod">－</td>'
        )
        return m.group(1) + td + m.group(3)

    return re.sub(
        r'(<tr><td class="l">[^<]*（([^）<]+)）</td>(?:(?!</tr>).)*?)(<td class="l why">)', cell, h, flags=re.S
    )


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
                f'<td class="l why">{html.escape(str(e))}<span class="zh">{c}</span></td>',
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


def llm_qa(facts):
    """2026-12-28 用戶「add Key issues QA in market daily」：全球最新關鍵議題問答（5 題，點題目展開）。
    2026-12-28 夜 用戶「answer should be more deepen insight」：回答加深——結論、原因與傳導、情境推演、
    對投資決策的影響、後續觀察五段；只出中文；數字逐題核對（已核對數據＋新聞標題以外的數字整題不用）。"""
    from free_llm import chat

    try:
        heads = [str(h) for h in M.news_headlines("0840")]
    except Exception as e:
        M.log(f"yifang QA headlines fail {e}")
        heads = []
    prompt = f"""你是台灣銀行財富管理部的資深市場策略分析師，讀者是理財主管與理專。請寫「全球關鍵議題問答」，重點是有深度的判斷，不是把新聞重講一遍。
已核對的最新數據（數字只能引用這裡與下方新聞標題出現過的，不可自行編造）：
{chr(10).join(facts)}

今天（{dt.date.today():%Y-%m-%d}）的新聞標題：
{chr(10).join("- " + h for h in heads[:45])}

輸出 JSON（不要任何其他文字）：
{{"qa":[{{"q_zh":"...","a_zh":"...","why":["...","...","..."],"scen":["基本情境：...","風險情境：..."],"i_zh":"...","watch":"..."}}]}}
- 共 5 題，每題一個目前全球市場最關鍵的議題，涵蓋：美國股市、台灣股市、利率與債市、匯率或商品、地緣政治或政策；各題不重複，以最近幾天的發展為主。
- q_zh：投資人真正想問的問題，一句話，不超過30字。
- a_zh：結論，2句。第一句直接回答問題並表明立場（偏多、偏空或中性及理由），第二句點出市場目前可能看錯或低估的地方。不超過110字。
- why：3點，寫原因與傳導路徑，每點要寫出「A 變動 → 透過什麼管道 → 影響 B」的因果，並說明這次與過去類似情況相同或不同之處；每點不超過70字。
- scen：2點。「基本情境：」寫最可能的發展與成立的條件；「風險情境：」寫會推翻基本情境的觸發事件，以及發生後哪類資產先受影響；每點不超過80字。
- i_zh：對投資決策的影響，2句，寫資產配置比重、存續期間、幣別或產業方向該如何調整，以及什麼條件下要改變做法；不點名推薦個別標的。不超過110字。
- watch：接下來要盯的2到3個具體指標或事件，一句話，不超過50字。
- 一律繁體中文、台灣用語；不用「值得注意的是」「關鍵在於」「全面」這類空話；不要重複題目或數據表的句子。
- 漲跌方向與幅度一律以上列數據為準；數據與標題都沒有的數字（殖利率、匯率、均線、目標價、機率）不要寫，用文字描述方向即可。
- 深度與寫法比照這個範例（只學寫法，題目與內容要依今天的數據和新聞重寫，不可照抄）：
{{"q_zh": "黃金自高點跌逾三成，還能當避險資產嗎？",
"a_zh": "短期避險效果不佳，立場偏保守。這次地緣事件發生時金價仍下跌，原因是美元與實質利率同時走高；市場可能低估高檔追價的槓桿部位仍在出清，印度黃金貸款市場已出現動盪。",
"why": ["升息預期 → 實質利率上升 → 持有不孳息黃金的機會成本提高，資金轉向美元短債。", "美元走強 → 以美元計價的黃金對非美買家變貴 → 實體需求轉弱。", "金價下跌 → 黃金質押貸款擔保不足 → 追繳與賣壓擴大；與過去「戰事起、金價漲」不同，這次股票與黃金同跌。"],
"scen": ["基本情境：升息預期消退前金價維持弱勢整理；條件是美元與殖利率維持高檔。", "風險情境：衝突擴大到影響能源供應或聯準會轉向，金價急彈；反之槓桿部位續出清，跌勢會延伸到白銀等貴金屬。"],
"i_zh": "黃金維持資產組合中的小比重，不加碼攤平。避險需求改由美元短天期債與現金部位承擔，等美元與殖利率回落再分批回補。",
"watch": "美元指數、美債實質利率、黃金ETF持有量變化。"}}"""
    nums = lambda t: {n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", t) if len(n.replace(",", "")) >= 2}
    ok_nums = nums("\n".join(facts) + "\n" + "\n".join(heads)) | {str(dt.date.today().year)}

    def ask():
        raw = chat(prompt)
        try:
            j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        except Exception:
            raw = chat("把下列內容修正成合法 JSON，只輸出 JSON，不改文字內容：\n" + raw)
            j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        good = []
        for x in j.get("qa", []):
            if not (isinstance(x, dict) and x.get("q_zh") and x.get("a_zh")):
                continue
            for k in ("why", "scen"):
                x[k] = [str(v) for v in x.get(k) or [] if v] if isinstance(x.get(k), list) else []
            # 只核對陳述事實的欄位；i_zh／scen／watch 是做法與情境，裡面的比重數字不算行情數據
            txt = " ".join([str(x.get(k) or "") for k in ("q_zh", "a_zh")] + x["why"])
            bad = nums(txt) - ok_nums
            if bad:
                M.log(f"yifang QA drop（數字未核對 {sorted(bad)[:4]}）：{str(x['q_zh'])[:30]}")
                continue
            good.append(x)
        return good

    best = []
    for _ in range(3):  # 核對後不足 4 題就重問，最多三次，取題數最多的一次
        try:
            got = ask()
        except Exception as e:
            M.log(f"yifang QA ask fail {str(e)[:80]}")
            continue
        if len(got) > len(best):
            best = got
        if len(best) >= 4:
            break
    return best[:6]


def llm_must(facts):
    """2026-12-28 用戶「market daily add what must know today」：第一區塊「今日必知」——今天一定要知道的 5 件事（只出中文）。"""
    from free_llm import chat

    prompt = f"""你是台灣銀行財富管理部的市場分析師。請整理「今日必知」：今天（{dt.date.today():%Y-%m-%d}）理財人員開盤前一定要知道的 5 件事。
以下是已核對的最新數據（只能引用這些數字，不可自行編造其他數字）：
{chr(10).join(facts)}

請上網查今天相關新聞，輸出 JSON（不要任何其他文字）：
{{"must":[{{"t":"...","why":"...","watch":"..."}}]}}
- 共 5 則，依重要性排序，涵蓋：昨夜美股收盤重點、今日台股開盤要看什麼、利率匯率或商品的重要變化、今明兩天要公布的重要數據或事件、一則重大政策或地緣消息；各則不重複。
- t：一句話講發生什麼，繁體中文、台灣用語，不超過40字，要有數字就用上列數據。
- why：為什麼重要、對市場的影響，1到2句，不超過100字。
- watch：接下來要看的指標、時間或事件，1句，不超過50字；不點名推薦個別標的。
- 漲跌方向與幅度一律以上列數據為準；事件與時間要有新聞根據，查不到就只描述數據，不要猜。
- 上列數據沒有的數字（殖利率、匯率、期指、均線、點數）一律不要寫；沒有數據的項目只寫事件本身。"""
    try:
        raw = chat(prompt, web=True)
    except Exception as e:
        M.log(f"yifang MUST web LLM fail → headlines：{str(e)[:80]}")
        heads = M.news_headlines("0840")
        raw = chat(
            prompt.replace("請上網查今天相關新聞", "以下是今天的新聞標題，請據此整理").replace(
                "，輸出 JSON", "：\n" + "\n".join(f"- {h}" for h in heads) + "\n\n輸出 JSON", 1
            )
        )
    try:
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception:
        raw = chat("把下列內容修正成合法 JSON，只輸出 JSON，不改文字內容：\n" + raw)
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    # 免費模型會自己編數字（實測：10年債「跌破1.5%」、道瓊期指「跌190點」）→ 逐則核對：
    # 文中每個兩位數以上的數字都必須出現在已核對數據裡，否則整則不用。
    nums = lambda t: {n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", t) if len(n.replace(",", "")) >= 2}
    ok_nums = nums("\n".join(facts)) | {str(dt.date.today().year)}
    good = []
    for x in j.get("must", []):
        if not (isinstance(x, dict) and x.get("t")):
            continue
        bad = nums(" ".join(str(x.get(k) or "") for k in ("t", "why", "watch"))) - ok_nums
        if bad:
            M.log(f"yifang MUST drop（數字未核對 {sorted(bad)[:4]}）：{str(x.get('t'))[:30]}")
            continue
        good.append(x)
    return good[:5]


def must_items(facts):
    """今日必知＝模型整理且數字核對過的則數；不足 5 則時用已核對數據與當日新聞標題直接補（不經模型）。"""
    try:
        good = llm_must(facts)
    except Exception as e:
        M.log(f"yifang MUST fail {e}")
        good = []
    if len(good) >= 5:
        return good
    row = {}
    for f in facts:
        m = re.match(r"^(\S+) (\d+/\d+) 收 ([\d,.]+)，[+-][\d,.]+（([+-][\d.]+%)）", f)
        if m:
            row[m.group(1)] = m.groups()
    fill = []
    us = [row[k] for k in ("道瓊工業", "標普500", "那斯達克", "費城半導體") if k in row]
    if us:
        fill.append({"t": f"美股 {us[0][1]} 收盤：" + "、".join(f"{n} {c}（{p}）" for n, _, c, p in us)})
    if "加權指數" in row:
        n, d, c, pc = row["加權指數"]
        fl = next((f for f in facts if f.startswith("三大法人")), "")
        fill.append({"t": f"台股 {d} 收盤：加權指數 {c}（{pc}）", "why": fl})
    try:
        for h in M.news_headlines("0840"):
            fill.append({"t": str(h)})
    except Exception as e:
        M.log(f"yifang MUST headlines fail {e}")
    seen = " ".join(x["t"] for x in good)
    for x in fill:
        if len(good) >= 5:
            break
        if x["t"][:8] not in seen:
            good.append(x)
    return good


def must_en(must):
    """今日必知加英文對照（一次免費模型呼叫，只翻譯不加內容；失敗則只留中文）"""
    keys = [(i, k) for i, x in enumerate(must) for k in ("t", "why", "watch") if x.get(k)]
    if not keys:
        return must
    try:
        from free_llm import chat

        raw = chat(
            "把以下每一句翻成簡單易懂的英文，數字、日期與公司名照原文，不加原文沒有的資訊。"
            '只輸出 JSON：{"1":"...","2":"..."}，不要其他文字。\n\n'
            + "\n".join(f"{n + 1}. {must[i][k]}" for n, (i, k) in enumerate(keys))
        )
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as e:
        M.log(f"yifang MUST translate fail {str(e)[:80]}")
        return must
    for n, (i, k) in enumerate(keys):
        en = str(j.get(str(n + 1)) or "").strip()
        if en:
            must[i][k + "_en"] = en
    return must


def must_html(must):
    out = ""
    for i, x in enumerate(must, 1):
        e = lambda k: html.escape(str(x.get(k) or ""))
        two = lambda k: (f'<p>{e(k + "_en")}</p>' if x.get(k + "_en") else "") + f'<p class="zh{"" if x.get(k + "_en") else " solo"}">{e(k)}</p>'
        more = (two("why") if x.get("why") else "") + (
            f'<h3>What to watch<span class="zh">後續觀察</span></h3>{two("watch")}' if x.get("watch") else ""
        )
        head = f'<span class="t"><b>{i}</b></span>{two("t")}'
        out += (
            f'<details class="pt"><summary>{head}</summary><div class="more">{more}</div></details>'
            if more
            else f'<div class="pt">{head}</div>'
        )
    return out


def must_section(must):
    return f'<section id="must"><h2>Must Know Today<span class="zh">今日必知</span></h2><div class="pts must">{must_html(must)}</div></section>' if must else ""


def qa_en(qa):
    """關鍵議題問答加英文對照（同 must_en：一次免費模型呼叫，只翻譯不加內容；失敗則只留中文）"""
    keys = [(i, k, None) for i, x in enumerate(qa) for k in ("q_zh", "a_zh", "i_zh", "watch") if x.get(k)]
    keys += [(i, k, n) for i, x in enumerate(qa) for k in ("why", "scen") for n in range(len(x.get(k) or []))]
    if not keys:
        return qa
    src = lambda i, k, n: qa[i][k] if n is None else qa[i][k][n]
    try:
        from free_llm import chat

        raw = chat(
            "把以下每一句翻成簡單易懂的英文，數字、日期與公司名照原文，箭頭 → 保留，不加原文沒有的資訊。"
            '只輸出 JSON：{"1":"...","2":"..."}，不要其他文字。\n\n'
            + "\n".join(f"{m + 1}. {src(*t)}" for m, t in enumerate(keys))
        )
        j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as e:
        M.log(f"yifang QA translate fail {str(e)[:80]}")
        return qa
    for m, (i, k, n) in enumerate(keys):
        en = str(j.get(str(m + 1)) or "").strip()
        if not en:
            continue
        if n is None:
            qa[i][k + "_en"] = en
        else:
            qa[i].setdefault(k + "_en", [""] * len(qa[i][k]))[n] = en
    return qa


def qa_html(qa):
    out = ""
    for x in qa:
        e = lambda k: html.escape(str(x.get(k) or ""))
        two = lambda k: (f'<p>{e(k + "_en")}</p>' if x.get(k + "_en") else "") + f'<p class="zh{"" if x.get(k + "_en") else " solo"}">{e(k)}</p>'

        def ul(k):
            ens = x.get(k + "_en") or []
            return "".join(
                "<li>"
                + (f'{html.escape(ens[n])}<span class="zh">{html.escape(str(v))}</span>' if n < len(ens) and ens[n] else html.escape(str(v)))
                + "</li>"
                for n, v in enumerate(x.get(k) or [])
            )

        more = two("a_zh")
        if x.get("why"):
            more += f'<h3>Drivers and transmission<span class="zh">原因與傳導</span></h3><ul>{ul("why")}</ul>'
        if x.get("scen"):
            more += f'<h3>Scenarios<span class="zh">情境推演</span></h3><ul>{ul("scen")}</ul>'
        if x.get("i_zh"):
            more += f'<h3>Investment impact<span class="zh">對投資決策的影響</span></h3>{two("i_zh")}'
        if x.get("watch"):
            more += f'<h3>What to watch<span class="zh">後續觀察</span></h3>{two("watch")}'
        out += f'<details class="pt"><summary>{two("q_zh")}</summary><div class="more">{more}</div></details>'
    return out


def points_html(pts):
    # 中英對照：每則獨立段落，中文一段、英文另起一段（不用列點）
    # 2026-12-26 用戶「點選要打開內文」：有內文(zh_more)的重點做成可展開列，點選就地展開
    out = ""
    for p in pts:
        zh, en = html.escape(p["zh"]), html.escape(p.get("en") or "")
        head = (f"<p>{en}</p>" if en else "") + f'<p class="zh{"" if en else " solo"}">{zh}</p>'
        if p.get("zh_more"):
            em = html.escape(str(p.get("en_more") or ""))
            more = (f"<p>{em}</p>" if em else "") + (
                f'<p class="zh{"" if em else " solo"}">{html.escape(str(p["zh_more"]))}</p>'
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
        return "<p>News is not available now. 新聞暫無法取得。</p>"
    E = M._translate([x for _, g in groups for x in g]) if use_llm else {}
    out = ""
    for cat, g in groups:
        out += f'<div class="col"><h3>{bi(cat)}</h3>'
        for x in g:
            e = {
                k: html.unescape(v)
                for k, v in E.get(x["id"], {}).items()
                if isinstance(v, str)
            }
            w = x["when"]
            et, eb = e.get("t"), e.get("b")
            out += (
                f'<details><summary><span class="t">{w.month}/{w.day} {w:%H:%M}</span><span>'
                + (html.escape(et) if et else "")
                + f'<span class="zh{"" if et else " solo"}">{html.escape(x["title"])}</span></span></summary><div class="nb">'
                + (f"<p>{html.escape(eb)}</p>" if eb else "")
                + f'<p class="zh{"" if eb else " solo"}">{html.escape(x["body"])}</p>'
                + f'<a class="src" href="https://news.cnyes.com/news/id/{x["id"]}" target="_blank" rel="noopener">Original article 鉅亨網原文</a></div></details>'
            )
        out += "</div>"
    return f'<div class="cols">{out}</div>'


CSS = """
/* 2026-12-28 用戶「market daily 字體太大了 請恢復 跟expert daily 一樣」：頭條不再放大（原 28px／各欄首則 23px），標題一律 19／18px，與 Expert Daily 相同 */
:root{--bg:#fff;--ink:#111;--sub:#555;--line:#d9d9d9;--rule:#111;--navy:#0b2a4a;--soft:#f6f4ef;--up:#C00000;--dn:#00703C;
--serif:"Times New Roman",Times,"Songti TC","Noto Serif TC","PMingLiU",serif;--sans:-apple-system,"Helvetica Neue","PingFang TC",sans-serif;--head:"Times New Roman",Times,"PingFang TC","Heiti TC",sans-serif}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.7 var(--serif);-webkit-text-size-adjust:100%}
.hero{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 24px 8px;border-bottom:3px double var(--rule)}
.hero .in{max-width:1280px;margin:0 auto;display:grid;grid-template-columns:1fr auto 1fr;align-items:end;gap:12px}
h1{margin:0;text-align:center;font:700 46px/1.15 var(--serif);letter-spacing:.01em;color:var(--ink)}
h1 small{display:block;margin-top:4px;font:400 13px/1.5 var(--sans);letter-spacing:.44em;padding-left:.44em;text-transform:uppercase;color:var(--sub)}
.hero .d{font:15px/1.5 var(--sans);color:var(--sub)}
.hero .d:last-child{text-align:right;display:flex;justify-content:flex-end;align-items:center;gap:12px}
/* 2026-12-28 用戶「右上角都要有搜尋欄位」：四個站共用（SEARCH_HTML／SEARCH_JS），輸入即篩選頁面條目 */
#q{width:230px;max-width:100%;padding:5px 8px;border:1px solid var(--rule);border-radius:2px;background:#fff;color:var(--ink);font:16px/1.4 var(--sans);-webkit-appearance:none;appearance:none}
#q:focus{outline:2px solid var(--navy);outline-offset:1px}
#qn{font:13px/1.5 var(--sans);color:var(--sub);white-space:nowrap}
.qhide{display:none!important}
main{max-width:1280px;margin:0 auto;padding:0 24px 56px}
nav{position:sticky;top:var(--hh,96px);z-index:4;display:flex;background:var(--bg);border-bottom:1px solid var(--line);margin-bottom:6px}
nav a{flex:1;text-align:center;padding:10px 0 7px;color:var(--ink);text-decoration:none;font:700 17px/1.5 var(--serif);letter-spacing:0;border-bottom:3px solid transparent;transition:color .15s,border-color .15s}
nav a:hover{color:var(--navy)}
nav a.on{color:var(--navy);border-bottom-color:var(--navy)}
section{padding:18px 0 10px;scroll-margin-top:calc(var(--hh,96px) + 56px)}
h2{margin:0 0 12px;font:700 24px/1.4 var(--serif);color:var(--ink)}
h3{margin:28px 0 6px;padding-bottom:5px;border-bottom:1px solid var(--rule);font:700 17px/1.5 var(--head)}
.zh{color:var(--sub)}
span.zh{display:block;font-size:15px;font-weight:400;line-height:1.45}
h2 span.zh,nav span.zh{display:inline;margin-left:10px;font:400 15px/1.5 var(--serif);letter-spacing:0}
.pts{display:grid;grid-template-columns:1.35fr 1fr;column-gap:32px;margin-bottom:6px}
.pt{padding:12px 0;border-bottom:1px solid var(--line);cursor:pointer;transition:background .15s}
.pt p{margin:0}
.pt>p:first-child,.pt summary>p:first-child{font:700 19px/1.45 var(--serif)}
.pt p.zh{font:400 15px/1.55 var(--serif);margin-top:4px}
.pts .pt:first-child{grid-row:1 / span 8;border-bottom:none;border-right:1px solid var(--line);padding-right:32px}

.pts .pt:first-child p.zh{font-size:17px}
.pt .more p{font:400 17px/1.7 var(--serif)}.pt .more p.zh{font-size:15px;line-height:1.6}
.pts .pt:last-child{border-bottom:none}
.pt summary{display:block;list-style:none}
.qa .more ul{margin:0 0 4px;padding-left:1.3em}.qa .more li{font:400 17px/1.7 var(--serif);margin:0 0 4px}
.must .pt span.t{display:block;font:700 15px/1.5 "Times New Roman",Times,serif;color:var(--sub)}.must .pt span.t+p{font:700 19px/1.45 var(--serif);color:inherit;margin-top:0}
.qa .more h3,.must .more h3{margin:14px 0 6px;font-size:17px;letter-spacing:0;color:var(--navy);border-bottom:none;border-top:1px solid var(--line);padding:8px 0 0}
.qa .more h3 span.zh,.must .more h3 span.zh{display:inline;margin-left:8px;font:400 15px/1.5 var(--serif);letter-spacing:0}
.qa .pt:last-child{border-bottom:none}.qa .pt summary::after{content:"Answer 看回答"}.qa .pt[open] summary::after{content:"Close 收合"}
.pt summary::-webkit-details-marker{display:none}
.pt summary::after{content:"Read more 展開內文";display:block;margin-top:6px;font:15px/1.5 var(--head);letter-spacing:0;color:var(--navy)}
.pt[open] summary::after{content:"Close 收合"}
.pt[open],.pt.on{background:#fff8dc;padding-left:12px;padding-right:12px}
.more{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}
.more p+p{margin-top:4px}
.tw{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font:17px/1.6 var(--serif);font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid #e6e6e6}
th{font-weight:600;font-size:15px;line-height:1.4;color:var(--sub);border-bottom:1px solid var(--rule);vertical-align:bottom}
td.l,th:first-child{text-align:left}
td.l:first-child{font-weight:600}
tbody tr:hover{background:var(--soft)}
.mv td:last-child{white-space:normal;text-align:left;min-width:14em;font-size:15px;line-height:1.5;color:var(--sub);font-weight:400}
.mv th:last-child{text-align:left}
tr.b td{font-weight:700;border-top:1px solid var(--rule)}
.pos{color:var(--up)}.neg{color:var(--dn)}
.chip{font-weight:700}
.cols{display:grid;grid-template-columns:repeat(3,1fr)}
.col{padding:0 24px;border-right:1px solid var(--line);min-width:0}
.col:first-child{padding-left:0}.col:last-child{padding-right:0;border-right:none}
.col h3{margin:0;padding:6px 0 2px;border-bottom:none;border-top:1px solid var(--rule);font-size:17px;letter-spacing:0;color:var(--navy)}
.col h3 span.zh{display:inline;margin-left:8px;font:400 15px/1.5 var(--serif);letter-spacing:0}
#news details{border-bottom:1px solid var(--line);padding:12px 0;transition:background .15s}
#news details:last-child{border-bottom:none}
#news summary{display:block;cursor:pointer;list-style:none}
#news summary::-webkit-details-marker{display:none}
summary .t{display:block;font:13px/1.6 var(--sans);letter-spacing:.04em;color:var(--sub);font-variant-numeric:tabular-nums}
summary>span:not(.t){display:block;font:700 18px/1.45 var(--serif)}
summary>span:not(.t) .zh{font-family:var(--serif);margin-top:3px}

#news summary:hover>span:not(.t){color:var(--navy)}
#news details[open]{background:#fff8dc;padding:12px}
.nb{margin:8px 0 0}.nb p{margin:0 0 6px}
.src{font:15px/1.6 var(--sans);color:var(--navy);text-underline-offset:3px}
.tts{display:flex;gap:8px;margin:2px 0 10px;max-width:420px}
.tts button{flex:1;padding:5px 0;border:1px solid var(--rule);border-radius:2px;background:#fff;color:var(--ink);font:15px/1.6 var(--sans);cursor:pointer}
.tts button:hover{background:var(--soft)}
.tts button.on{background:var(--ink);color:#fff}
iframe.rel{display:block;width:100%;height:calc(100vh - var(--hh,96px) - 150px);min-height:560px;border:0;margin-bottom:8px;background:#fff}
@media(max-width:760px){.hero{padding:8px 14px 6px}.hero .in{grid-template-columns:1fr;gap:0}h1{font-size:32px}h1 small{margin-top:2px}
.hero .d{text-align:center;font-size:13px}.hero .d:last-child{justify-content:center;margin-top:4px}.hero .d:last-child .upd{display:none}#q{width:100%}
main{padding:0 14px 40px}nav span.zh{display:block;margin:0;font-size:13px;letter-spacing:.04em}nav a{font-size:15px;letter-spacing:0}
section{scroll-margin-top:calc(var(--hh,80px) + 70px)}h2{font-size:22px}
.pts{grid-template-columns:1fr}.pts .pt:first-child{grid-row:auto;border-right:none;padding-right:0;border-bottom:1px solid var(--line)}

.pts .pt[open]:first-child{padding-right:12px}
.cols{grid-template-columns:1fr}.col,.col:first-child,.col:last-child{padding:0;border-right:none;margin-bottom:18px}}

.zh.solo,.pt p.zh.solo,.pts .pt:first-child p.zh.solo{color:inherit;font:inherit;margin-top:0}
.mv td.prod{white-space:normal;text-align:left;min-width:11em;font-size:15px;line-height:1.5;font-weight:400}
.mv th:nth-last-child(2){text-align:left}
"""

SEARCH_HTML = '<span id="qn"></span><input id="q" type="search" aria-label="Search 搜尋" autocomplete="off">'
SEARCH_JS = """(function(){const q=document.getElementById('q'),n=document.getElementById('qn');if(!q)return;
const SEL='.grid>details,.all>.grid>details,.pts>.pt,.qa>.pt,.cols details';
function run(){const k=q.value.trim().toLowerCase();const items=[...document.querySelectorAll(SEL)];let hit=0;
items.forEach(e=>{const ok=!k||e.textContent.toLowerCase().includes(k);e.classList.toggle('qhide',!ok);if(ok&&k)hit++;
 e.querySelectorAll('.rd .en').forEach(r=>r.classList.toggle('qhide',!!k&&!r.textContent.toLowerCase().includes(k)&&ok&&[...e.querySelectorAll('.rd .en')].some(x=>x.textContent.toLowerCase().includes(k))))});
document.querySelectorAll('details.all').forEach(d=>{if(k)d.open=true});
document.querySelectorAll('main section').forEach(s=>{const its=s.querySelectorAll(SEL);s.classList.toggle('qhide',!!k&&its.length>0&&![...its].some(e=>!e.classList.contains('qhide')))});
document.querySelectorAll('main section h3').forEach(h=>{let x=h.nextElementSibling,any=false,has=false;while(x&&x.tagName!=='H3'&&x.tagName!=='H2'){const its=x.matches&&x.matches(SEL)?[x]:[...(x.querySelectorAll?x.querySelectorAll(SEL):[])];if(its.length){has=true;if(its.some(e=>!e.classList.contains('qhide')))any=true}x=x.nextElementSibling}h.classList.toggle('qhide',!!k&&has&&!any)});
n.textContent=k?hit+' found':'';}
let t;q.addEventListener('input',()=>{clearTimeout(t);t=setTimeout(run,150)});
q.addEventListener('keydown',e=>{if(e.key==='Escape'){q.value='';run()}});
addEventListener('resize',()=>{const h=document.querySelector('.hero');if(h)document.documentElement.style.setProperty('--hh',h.offsetHeight+'px')});})();"""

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
function txt(d){const s=d.querySelector('summary>span:not(.t)');const z=s.querySelector('.zh');
const et=Array.from(s.childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent).join('');
const zb=d.querySelector('.nb p.zh'),eb=d.querySelector('.nb p:not(.zh)');
return{zh:[z?z.textContent:'',zb?zb.textContent:''].filter(Boolean).join('。'),en:[et,eb?eb.textContent:''].filter(Boolean).join('. ')}}
document.querySelectorAll('#news details').forEach(d=>{const nb=d.querySelector('.nb');const bar=document.createElement('div');bar.className='tts';
bar.innerHTML='<button type="button" data-l="en">Read English</button><button type="button" data-l="zh">Read Chinese</button><button type="button" data-l="stop">Stop</button>';
nb.insertBefore(bar,nb.firstChild);
bar.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;const t=txt(d);
if(b.dataset.l==='stop'){S.cancel();clr()}else if(b.dataset.l==='zh')say([[t.zh,'zh-TW']],b);else say([[t.en,'en-US']],b)});
d.querySelector('summary').addEventListener('click',()=>{if(!d.open){document.querySelectorAll('details[open]').forEach(o=>{if(o!==d)o.open=false});
const t=txt(d);say([[t.en,'en-US'],[t.zh,'zh-TW']])}else{S.cancel();clr()}})});
function ptx(p){const g=q=>Array.from(p.querySelectorAll(q)).map(x=>x.textContent).join(' ');return[[g('p:not(.zh)'),'en-US'],[g('p.zh'),'zh-TW']]}
document.querySelectorAll('.pt').forEach(p=>{if(p.tagName==='DETAILS'){p.querySelector('summary').addEventListener('click',()=>{if(!p.open){document.querySelectorAll('details[open]').forEach(o=>{if(o!==p)o.open=false});say(ptx(p))}
else{S.cancel();clr()}})}
else p.addEventListener('click',()=>{if(p.classList.contains('on')){S.cancel();clr();return}say(ptx(p),p)})});
window.addEventListener('pagehide',()=>S.cancel())})();"""

_EN_TAG = re.compile(r'<(span|p) class="en">.*?</\1>', re.S)


def zh_only_html(H):
    """2026-12-28 夜 用戶「market 也都改為中文」：成品只留中文，英文對照（class="en"）整段拿掉；script/style 不動。"""
    parts = re.split(r"(<script\b.*?</script>|<style\b.*?</style>)", H, flags=re.S)
    return "".join(p if p.startswith(("<script", "<style")) else _EN_TAG.sub("", p) for p in parts)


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
    qa = []
    if use_llm:
        try:
            qa = qa_en(llm_qa(f_us + f_us2 + f_tw + f_tw2 + f_fl))
        except Exception as e:
            M.log(f"yifang QA fail {e}")
    must = []
    if use_llm:
        must = must_en(must_items(f_us + f_us2 + f_tw + f_tw2 + f_fl))
    must_nav = '<a href="javascript:void(0)" data-t="must" class="on">今日必知</a>' if must else ""
    us_on = "" if must else ' class="on"'
    qa_nav = '<a href="javascript:void(0)" data-t="qa">關鍵議題</a>' if qa else ""
    qa_sec = (
        f'<section id="qa"><h2>Key Issues Q&amp;A<span class="zh">關鍵議題問答</span></h2><div class="qa">{qa_html(qa)}</div></section>' if qa else ""
    )
    H = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Daily {today:%Y-%m-%d}</title><style>{CSS}{REL_CSS}{NOTE_CSS}</style></head><body>
<div class="hero"><div class="in"><div class="d">{today:%B} {today.day}, {today.year}</div><h1>Market Daily</h1><div class="d"><span class="upd">Updated {now:%H:%M}</span>{SEARCH_HTML}</div></div></div><main>
<nav>{must_nav}<a href="javascript:void(0)" data-t="us"{us_on}>美股市場</a><a href="javascript:void(0)" data-t="tw">台股市場</a>{qa_nav}<a href="javascript:void(0)" data-t="news">新聞頭條</a><a href="javascript:void(0)" data-t="rel">市場關聯</a></nav>
{must_section(must)}
<section id="us"><h2>US Market<span class="zh">美股市場</span></h2><div class="pts">{points_html(p_us)}</div>{us_t}<h3>{bi("權值股", "Large caps")}</h3>{us_s}{mv_us}</section>
<section id="tw"><h2>Taiwan Market<span class="zh">台股市場</span></h2><div class="pts">{points_html(p_tw)}</div>{tw_t}<h3>{bi("權值股", "Large caps")}</h3>{tw_s}{fl}{mv_tw}</section>
{qa_sec}
<section id="news"><h2>Headlines<span class="zh">新聞頭條</span></h2>{news_html(use_llm=use_llm)}</section>
{REL}
</main>{NOTE_HTML}<script>{JS}</script><script>{SEARCH_JS}</script><script>{REL_JS}</script><script>{NOTE_JS}</script></body></html>"""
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


# 2026-12-28 用戶「不喜歡跟宜芳日報的風格不一」「請從底層重建」：市場關聯不再內嵌外站頁面，
# 改由宜芳日報自己的元件與繪圖程式產生（頭條＋短訊、表格、方角黑線關聯圖、點方塊就地展開）；
# 資料於開啟頁面時直接讀市場關聯公開站各頁內的 JSON（永遠是最新一版），讀不到時顯示原站連結。
REL_URL = "https://iriswen518-alt.github.io/market-map/"
REL = (
    '<section id="rel"><h2>Relation Maps</h2>'
    '<div class="rtabs" id="rmaps"></div><div class="rtabs sm" id="rper"></div><p class="rnote" id="rnote"></p>'
    '<div class="pts" id="rconcl"></div>'
    f'<h3>{bi("各市場數據", "Market data")}</h3><div class="tw"><table class="rdata"><thead><tr>'
    f'<th>{bi("項目", "Item")}</th><th>{bi("說明", "Summary")}</th></tr></thead><tbody id="rdata"></tbody></table></div>'
    f'<h3>{bi("關聯圖", "Relation map")}</h3><div class="tw rmap"><svg id="rsvg" xmlns="http://www.w3.org/2000/svg"></svg></div>'
    '<div id="rdetail" hidden></div>'
    f'<p class="rnote">{bi("紅色＝上漲、綠色＝下跌，顏色越深幅度越大；橘色虛線＝本期與常態關係背離；線越粗＝關係越重要。點方塊看上下游。", "Red = up, green = down; darker = larger move. Dashed orange = the link diverged from the norm this period. Thicker lines = more important links. Click a box to see what drives it and what it affects.")}</p>'
    f'<a class="src" href="{REL_URL}" target="_blank" rel="noopener">Open the original relation maps 另開原版關聯圖</a></section>'
)
REL_CSS = """
.rtabs{display:flex;flex-wrap:wrap;border-bottom:1px solid var(--line);margin:0 0 6px}
.rtabs button{flex:0 0 auto;padding:9px 18px 6px;border:0;border-bottom:3px solid transparent;background:none;color:var(--ink);font:600 15px/1.5 var(--sans);letter-spacing:.06em;cursor:pointer}
.rtabs button:hover{color:var(--navy)}
.rtabs button.on{color:var(--navy);border-bottom-color:var(--navy)}
.rtabs button .zh{display:inline;margin-left:6px;font-size:13px;letter-spacing:0}
.rtabs.sm button{font-size:14px;padding:6px 14px 4px}
.rnote{margin:6px 0;font:13px/1.6 var(--sans);color:var(--sub)}
.rnote .zh{font-size:13px}
#rconcl .pt{cursor:default}
table.rdata td{white-space:normal;text-align:left;vertical-align:top}
table.rdata td:first-child{white-space:nowrap;width:9em}
table.rdata th{text-align:left}
.rmap svg{display:block;width:100%;min-width:1100px;height:auto;font-family:var(--serif)}
.rmap.mob svg{min-width:0}
.rmap .colhead{font-size:14px;font-weight:700;letter-spacing:.1em;fill:var(--ink)}
.rmap .bandtxt{font-size:13px;fill:var(--sub);font-weight:600}
.rmap .band{fill:var(--soft)}
.rmap .node{cursor:pointer}
.rmap .node rect{fill:#fff;stroke:var(--ink);stroke-width:1}
.rmap .node .n1{font-size:14px;font-weight:600;fill:var(--ink)}
.rmap .node .n2{font-size:12.5px;fill:var(--sub)}
.rmap .node.up .n2{fill:var(--up)}.rmap .node.dn .n2{fill:var(--dn)}
.rmap .node.sel rect{stroke:var(--navy);stroke-width:3}
.rmap .edge path{fill:none;stroke:#bbb;stroke-width:1}
.rmap .edge.w3 path{stroke:var(--ink);stroke-width:2.2}.rmap .edge.w2 path{stroke:#777;stroke-width:1.4}
.rmap .edge.div path{stroke:#b36b00;stroke-dasharray:6 4}
.rmap .edge text{font-size:12px;fill:var(--sub);paint-order:stroke;stroke:#fff;stroke-width:4px;stroke-linejoin:round}
.rmap .edge.w3 text{fill:var(--ink);font-weight:600}.rmap .edge.div text{fill:#b36b00}
.rmap .dim{opacity:.13}
.rmap .edge.hi path{stroke:var(--navy);stroke-width:2.4}.rmap .edge.hi text{fill:var(--navy);font-weight:600}
.rmap.mob .edge text{display:none}.rmap.mob .edge.hi text{display:block}
#rdetail{background:#fff8dc;padding:14px 16px;margin:10px 0}
#rdetail h4{margin:0;font:700 22px/1.4 var(--serif)}
#rdetail h4 .zh{display:inline;margin-left:10px;font-size:15px}
#rdetail .tag{font:13px/1.6 var(--sans);color:var(--sub);margin-bottom:6px}
#rdetail p{margin:6px 0 0}
#rdetail p.zh{margin-top:2px;font-size:15px}
#rdetail h5{margin:14px 0 2px;padding-bottom:4px;border-bottom:1px solid var(--rule);font:700 17px/1.5 var(--head)}
#rdetail h5 .zh{display:inline;margin-left:8px;font-size:13px}
#rdetail .row{padding:6px 0;border-bottom:1px solid var(--line);font:15px/1.6 var(--serif)}
"""
REL_JS = r"""(function(){
const BASE='https://iriswen518-alt.github.io/market-map/';
const MAPS=[['index.html','Global Markets','全球市場'],['stock.html','Taiwan Stocks','台灣個股'],['industry.html','Taiwan Industries','台灣產業'],['us-stock.html','US Stocks','美國個股'],['us-industry.html','US Industries','美國產業']];
const $=id=>document.getElementById(id);if(!$('rsvg'))return;
const svg=$('rsvg'),box=svg.parentNode,cache={};let D=null,Z=null,pk=null,cur=null,P={},BW=184,BH=48,mob=null,mi=0;
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const tint=t=>esc(t).replace(/([+\-−]\d[\d,.]*(?:%|bp))|((?:貶|升)\d[\d.]*%)/g,(m,a,b)=>{if(!parseFloat((a||b).replace(/[^\d.]/g,'')))return m;const up=a?a[0]==='+':b[0]==='升';return '<span class="'+(up?'pos':'neg')+'">'+m+'</span>'});
const two=(e,z,f)=>{f=f||tint;return e!=null&&z!=null&&e!==z?'<p>'+f(e)+'</p><p class="zh">'+f(z)+'</p>':'<p class="zh solo">'+f(e!=null?e:z)+'</p>'};
const inl=(e,z)=>z!=null&&e!==z?esc(e)+'<span class="zh">'+esc(z)+'</span>':esc(e);
const per=d=>d?d.periods.find(p=>p.key===pk)||d.periods[0]:null;
const zn=id=>{if(!Z)return null;const n=Z.nodes.find(x=>x.id===id);return n?n.name:null};
function layoutDesk(){const W=1340,NC=D.cols.length,COLW=W/NC,GAP=84,TOP=100;BW=Math.min(184,COLW-60);BH=48;
 const cnt=D.cols.map(()=>[0,0]);D.nodes.forEach(n=>cnt[n.col][n.band]++);
 const maxTop=Math.max(1,...cnt.map(c=>c[0])),maxBot=Math.max(0,...cnt.map(c=>c[1]));
 const T2=TOP+maxTop*GAP+60,H=maxBot?T2+maxBot*GAP+10:TOP+maxTop*GAP+10,idx=D.cols.map(()=>[0,0]);P={};
 D.nodes.forEach(n=>{const i=idx[n.col][n.band]++;P[n.id]={x:COLW*n.col+COLW/2,y:(n.band?T2:TOP)+i*GAP+BH/2}});
 let bg='';if(maxBot)bg+='<rect class="band" x="0" y="'+(T2-44)+'" width="'+W+'" height="'+(H-T2+44)+'"/><text class="bandtxt" x="12" y="'+(T2-22)+'">'+esc(D.bands[1])+'</text>';
 bg+='<text class="bandtxt" x="12" y="'+(TOP-30)+'">'+esc(D.bands[0])+'</text>';
 D.cols.forEach((c,i)=>bg+='<text class="colhead" x="'+(COLW*i+COLW/2)+'" y="36" text-anchor="middle">'+esc(String(c).toUpperCase())+'</text>');
 bg+='<line x1="0" y1="52" x2="'+W+'" y2="52" stroke="#111" stroke-width="1"/>';return[W,H,bg]}
function layoutMob(){const W=380,XS=[100,280],RG=68,HG=40;BW=164;BH=50;P={};let y=8,bg='';
 D.cols.forEach((c,ci)=>{bg+='<text class="colhead" x="12" y="'+(y+22)+'">'+esc(String(c).toUpperCase())+'</text>';y+=HG;
  [0,1].forEach(b=>{const ns=D.nodes.filter(n=>n.col===ci&&n.band===b);if(!ns.length)return;
   if(b===1){bg+='<text class="bandtxt" x="12" y="'+(y+10)+'">'+esc(D.bands[1])+'</text>';y+=22}
   ns.forEach((n,i)=>{P[n.id]={x:XS[i%2],y:y+Math.floor(i/2)*RG+BH/2}});y+=Math.ceil(ns.length/2)*RG});y+=14});return[W,y,bg]}
function path(a,b){const A=P[a],B=P[b],na=D.nodes.find(n=>n.id===a),nb=D.nodes.find(n=>n.id===b);
 if(!mob){if(na.col===nb.col&&Math.abs(A.x-B.x)<1){
   if(Math.abs(A.y-B.y)<=85){const d=B.y>A.y?1:-1;return['M'+A.x+','+(A.y+d*BH/2)+' L'+B.x+','+(B.y-d*BH/2),A.x+6,(A.y+B.y)/2+4,'start']}
   const x=A.x+BW/2,bx=x+46;return['M'+x+','+A.y+' C'+bx+','+A.y+' '+bx+','+B.y+' '+x+','+B.y,bx-8,(A.y+B.y)/2+4,'start']}
  const r=B.x>A.x,x1=A.x+(r?BW/2:-BW/2),x2=B.x+(r?-BW/2:BW/2),m=(x1+x2)/2;
  return['M'+x1+','+A.y+' C'+m+','+A.y+' '+m+','+B.y+' '+x2+','+B.y,x2+(r?-8:8),B.y-8,r?'end':'start']}
 if(Math.abs(A.y-B.y)<2){const r=B.x>A.x,x1=A.x+(r?BW/2:-BW/2),x2=B.x+(r?-BW/2:BW/2);return['M'+x1+','+A.y+' L'+x2+','+B.y,(x1+x2)/2,A.y-6,'middle']}
 const d=B.y>A.y?1:-1,y1=A.y+d*BH/2,y2=B.y-d*BH/2,dy=Math.max(24,Math.abs(y2-y1)/2)*d;
 if(Math.abs(A.x-B.x)<1&&Math.abs(B.y-A.y)>80){const sx=A.x<190?-1:1,x=A.x+sx*BW/2,bx=x+sx*14;return['M'+x+','+A.y+' C'+bx+','+A.y+' '+bx+','+B.y+' '+x+','+B.y,bx,(A.y+B.y)/2,sx<0?'start':'end']}
 return['M'+A.x+','+y1+' C'+A.x+','+(y1+dy)+' '+B.x+','+(y2-dy)+' '+B.x+','+y2,(A.x+B.x)/2,(y1+y2)/2,'middle']}
function draw(force){const m=box.clientWidth<700;if(m===mob&&!force)return;mob=m;box.classList.toggle('mob',m);
 const L=m?layoutMob():layoutDesk();svg.setAttribute('viewBox','0 0 '+L[0]+' '+L[1]);
 let s='<defs>'+[['1','#bbb'],['2','#777'],['3','#111'],['d','#b36b00'],['h','#0b2a4a']].map(k=>'<marker id="rar'+k[0]+'" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="'+k[1]+'"/></marker>').join('')+'</defs>'+L[2];
 D.edges.forEach(e=>{if(!P[e.a]||!P[e.b])return;const p=path(e.a,e.b),w=e.w||2;
  s+='<g class="edge w'+w+'" data-w="'+w+'" data-a="'+esc(e.a)+'" data-b="'+esc(e.b)+'"><path d="'+p[0]+'" marker-end="url(#rar'+w+')"/><text x="'+p[1]+'" y="'+p[2]+'" text-anchor="'+p[3]+'">'+esc(e.label)+'</text></g>'});
 D.nodes.forEach(n=>{const p=P[n.id];s+='<rect fill="#fff" x="'+(p.x-BW/2)+'" y="'+(p.y-BH/2)+'" width="'+BW+'" height="'+BH+'"/>'});
 D.nodes.forEach(n=>{const p=P[n.id];s+='<g class="node" data-id="'+esc(n.id)+'"><rect x="'+(p.x-BW/2)+'" y="'+(p.y-BH/2)+'" width="'+BW+'" height="'+BH+'"/><text class="n1" x="'+p.x+'" y="'+(p.y-3)+'" text-anchor="middle">'+esc(n.name)+'</text><text class="n2" x="'+p.x+'" y="'+(p.y+16)+'" text-anchor="middle"></text></g>'});
 svg.innerHTML=s;paint()}
function paint(){const p=per(D),vals={};if(!p)return;
 svg.querySelectorAll('.node').forEach(g=>{const id=g.dataset.id,n=D.nodes.find(x=>x.id===id),t=(p.sub&&p.sub[id]!==undefined)?p.sub[id]:(n.sub||'');
  g.querySelector('.n2').textContent=t;g.classList.remove('up','dn');
  const m=String(t).match(/([+\-−]|升|貶)\s*(\d[\d,]*\.?\d*)\s*(%|bp)/);
  if(!m){const c=(p.cls||{})[id];if(c&&!/持平/.test(t))g.classList.add(c);return}
  let v=parseFloat(m[2].replace(/,/g,''));if(m[3]==='bp')v=v/10;if(!v)return;const up=m[1]==='+'||m[1]==='升';g.classList.add(up?'up':'dn');vals[id]=[up,v]});
 const mx=Math.max(0,...Object.values(vals).map(x=>x[1]));
 svg.querySelectorAll('.node').forEach(g=>{const r=g.querySelector('rect'),x=vals[g.dataset.id];if(!x||!mx){r.style.fill='';return}
  const a=(.06+.42*Math.min(1,x[1]/mx)).toFixed(2);r.style.fill=x[0]?'rgba(192,0,0,'+a+')':'rgba(0,112,60,'+a+')'});
 svg.querySelectorAll('.edge').forEach(g=>{const dv=(p.edge||{})[g.dataset.a+'>'+g.dataset.b]==='div';g.classList.toggle('div',dv);
  g.querySelector('path').setAttribute('marker-end','url(#rar'+(dv?'d':g.dataset.w)+')')})}
function text(){const p=per(D),z=per(Z);
 $('rper').innerHTML=D.periods.map(x=>'<button type="button" data-p="'+esc(x.key)+'"'+(x.key===p.key?' class="on"':'')+'>'+esc(x.label)+'</button>').join('');
 $('rnote').innerHTML=inl(p.note||'',z?z.note:null);
 $('rconcl').innerHTML=(p.conclusion||[]).map((c,i)=>'<div class="pt">'+two(c,z&&z.conclusion?z.conclusion[i]:null)+'</div>').join('');
 const sp=s=>{const m=String(s).match(/^([^:：]{1,24})[:：]\s*(.*)$/);return m?[m[1],m[2]]:['',s]};
 $('rdata').innerHTML=(p.story||[]).map((c,i)=>{const a=sp(c),b=z&&z.story&&z.story[i]!=null?sp(z.story[i]):null;
  return '<tr><td class="l">'+inl(a[0],b?b[0]:null)+'</td><td class="l">'+tint(a[1])+(b?'<span class="zh">'+tint(b[1])+'</span>':'')+'</td></tr>'}).join('')}
function show(id){const d=$('rdetail');
 if(id===null||cur===id){cur=null;svg.querySelectorAll('.dim,.hi,.sel').forEach(x=>x.classList.remove('dim','hi','sel'));
  svg.querySelectorAll('.edge').forEach(g=>g.querySelector('path').setAttribute('marker-end','url(#rar'+(g.classList.contains('div')?'d':g.dataset.w)+')'));d.hidden=true;return}
 cur=id;const nb=new Set([id]);
 svg.querySelectorAll('.edge').forEach(g=>{const on=g.dataset.a===id||g.dataset.b===id;g.classList.toggle('hi',on);g.classList.toggle('dim',!on);
  g.querySelector('path').setAttribute('marker-end','url(#rar'+(on?'h':(g.classList.contains('div')?'d':g.dataset.w))+')');if(on){nb.add(g.dataset.a);nb.add(g.dataset.b)}});
 svg.querySelectorAll('.node').forEach(g=>{g.classList.toggle('dim',!nb.has(g.dataset.id));g.classList.toggle('sel',g.dataset.id===id)});
 const n=D.nodes.find(x=>x.id===id),p=per(D),z=per(Z),zN=Z?Z.nodes.find(x=>x.id===id):null,nm=x=>(D.nodes.find(q=>q.id===x)||{}).name||x;
 const pts=(p.points&&p.points[id])||n.points||[],zp=z?((z.points&&z.points[id])||(zN?zN.points:[])||[]):[];
 const W={3:'high',2:'medium',1:'low'},rel=(e,o,arrow)=>{const st=(p.edge||{})[e.a+'>'+e.b];const ze=Z?Z.edges.find(q=>q.a===e.a&&q.b===e.b):null,zo=zn(o);
  return '<div class="row">'+arrow(esc(nm(o)))+' — '+esc(e.label)+(Z?' · importance '+W[e.w||2]:'')+(st==='div'?' · <span style="color:#b36b00">'+(Z?'diverged this period':'本期背離')+'</span>':'')+(ze&&zo?'<span class="zh">'+esc(zo)+'：'+esc(ze.label)+'</span>':'')+'</div>'};
 const by=(x,y)=>(y.w||2)-(x.w||2),up=D.edges.filter(e=>e.b===id).sort(by).map(e=>rel(e,e.a,s=>s+' → this')).join(''),dn=D.edges.filter(e=>e.a===id).sort(by).map(e=>rel(e,e.b,s=>'this → '+s)).join('');
 const sub=(p.sub&&p.sub[id])||n.sub||'';
 d.innerHTML='<h4>'+inl(n.name,zN?zN.name:null)+'</h4><div class="tag">'+esc(D.cols[n.col])+' · '+esc(D.bands[n.band])+(sub?' · '+tint(sub):'')+' · '+esc(p.label)+'</div>'+
  pts.map((x,i)=>two(x,Z?zp[i]:null)).join('')+
  (up?'<h5>'+(Z?'Driven by<span class="zh">從哪裡來</span>':'從哪裡來')+'</h5>'+up:'')+(dn?'<h5>'+(Z?'Affects<span class="zh">影響到誰</span>':'影響到誰')+'</h5>'+dn:'');
 d.hidden=false}
async function load(i){mi=i;[...$('rmaps').children].forEach((b,k)=>b.classList.toggle('on',k===i));
 try{if(!cache[i]){const t=await(await fetch(BASE+MAPS[i][0],{cache:'no-store'})).text(),doc=new DOMParser().parseFromString(t,'text/html'),o={};
   doc.querySelectorAll('script[type="application/json"]').forEach(s=>{const w=s.closest('[data-lang]'),k=w?w.getAttribute('data-lang'):'zh';try{const j=JSON.parse(s.textContent);if(j&&j.nodes&&!o[k])o[k]=j}catch(e){}});
   if(!o.zh&&!o.en)throw new Error('no data');cache[i]=o}
  if(mi!==i)return;const o=cache[i];D=o.en||o.zh;Z=o.en&&o.zh?o.zh:null;if(!per(D)||per(D).key!==pk)pk=D.periods[0].key;cur=null;$('rdetail').hidden=true;text();draw(true)
 }catch(e){$('rconcl').innerHTML='<div class="pt"><p>The relation map data could not be loaded. Use the link below.</p><p class="zh">關聯圖資料讀取失敗，請用下方連結開啟。</p></div>';$('rdata').innerHTML='';svg.innerHTML=''}}
$('rmaps').innerHTML=MAPS.map((m,i)=>'<button type="button" data-i="'+i+'">'+m[1]+'<span class="zh">'+m[2]+'</span></button>').join('');
$('rmaps').addEventListener('click',e=>{const b=e.target.closest('button');if(b)load(+b.dataset.i)});
$('rper').addEventListener('click',e=>{const b=e.target.closest('button');if(!b||!D)return;pk=b.dataset.p;const c=cur;text();paint();if(c){cur=null;show(c)}});
svg.addEventListener('click',e=>{const g=e.target.closest('.node');if(g){show(g.dataset.id);if(cur)try{$('rdetail').scrollIntoView({block:'nearest',behavior:'smooth'})}catch(x){}}});
let rt;window.addEventListener('resize',()=>{clearTimeout(rt);rt=setTimeout(()=>{if(D){const c=cur;draw();if(c&&mob!==null){}}},150)});
load(0)})();"""


# 2026-12-31 用戶「Market Daily 要建立一個筆記框 可移動」「筆記內容再匯入notebook daily」：
# 浮動筆記框，拖曳標題列移動（位置記在瀏覽器），Enter＝換行，草稿自動存瀏覽器。
# 2026-12-31 用戶截圖底列（寫入筆記鈕＋提示）「移除」→ 無底列，⌘＋Enter 寫入，狀態顯示在標題列。
# 2026-12-31 用戶「筆記若輸入英文 第一個字為大寫」：開頭英文字母自動大寫（頁面即時改，後端也保底）。
# ⌘＋Enter → 本機 wd_note_server.py（127.0.0.1:8878）→ vault 91快速筆記 → Notebook Daily「我的筆記」。
# 公開頁是 https，Safari 擋 https→http 的 fetch，所以改開一個小視窗走 GET /nb（頂層導覽不受限），
# 寫完小視窗 postMessage 回來並自動關閉；本機 file:// 開啟時直接 fetch POST /notebook。筆記內容不上 GitHub。
NOTE_CSS = """
#mdn{position:fixed;right:24px;bottom:24px;z-index:60;width:340px;max-width:calc(100vw - 16px);background:#fff;
border:1px solid var(--ink);box-shadow:0 2px 10px rgba(0,0,0,.12)}
#mdn .hd{display:flex;align-items:center;justify-content:space-between;padding:6px 10px;border-bottom:1px solid var(--line);
cursor:move;user-select:none;-webkit-user-select:none;touch-action:none;font:700 15px/1.6 var(--head);color:var(--ink)}
#mdn .hd button{border:none;background:none;padding:0 4px;font:15px/1.6 var(--head);color:var(--navy);cursor:pointer}
#mdn textarea{display:block;width:100%;box-sizing:border-box;height:150px;min-height:70px;padding:8px 10px;border:none;
border-radius:0;outline:none;resize:vertical;background:#fff;color:var(--ink);font:17px/1.6 var(--serif)}
#mdn .ft{display:flex;align-items:center;gap:10px;padding:6px 10px;border-top:1px solid var(--line)}
#mdn .ft button{padding:3px 14px;border:1px solid var(--navy);border-radius:0;background:var(--navy);color:#fff;
font:15px/1.6 var(--head);cursor:pointer}
#mdn .hd i{margin-left:10px;font:400 13px/1.4 var(--head);color:var(--sub)}
#mdn.min textarea,#mdn.min .ft{display:none}#mdn.min{width:auto}#mdn.min .hd{border-bottom:none;gap:14px}
@media(max-width:760px){#mdn{display:none}}
"""
NOTE_HTML = (
    '<div id="mdn"><div class="hd"><span>Notes 筆記<i id="mdnh"></i></span><button type="button" id="mdnm">收合</button></div>'
    '<textarea id="mdnt" aria-label="Notes 筆記"></textarea>'
    '</div>'
)
NOTE_JS = r"""(function(){
const B=document.getElementById('mdn');if(!B)return;
const T=document.getElementById('mdnt'),H=document.getElementById('mdnh'),hd=B.querySelector('.hd');
const S='http://127.0.0.1:8878',LS=localStorage;
const get=k=>{try{return LS.getItem(k)}catch(e){return null}},set=(k,v)=>{try{LS.setItem(k,v)}catch(e){}};
T.value=get('md_note_draft')||'';
function cap(){const v=T.value,m=v.match(/^\s*/)[0].length,c=v.charAt(m);if(c>='a'&&c<='z'){const a=T.selectionStart,b=T.selectionEnd;T.value=v.slice(0,m)+c.toUpperCase()+v.slice(m+1);T.setSelectionRange(a,b)}}
T.addEventListener('input',e=>{if(!e.isComposing)cap();set('md_note_draft',T.value)});
function place(x,y){const r=B.getBoundingClientRect();
x=Math.max(0,Math.min(x,innerWidth-r.width));y=Math.max(0,Math.min(y,innerHeight-r.height));
B.style.left=x+'px';B.style.top=y+'px';B.style.right='auto';B.style.bottom='auto';return[x,y]}
function restore(){try{const p=JSON.parse(get('md_note_pos')||'null');if(p)place(p[0],p[1])}catch(e){}}
if(get('md_note_min')==='1')B.classList.add('min');
const mb=document.getElementById('mdnm');
const lab=()=>{mb.textContent=B.classList.contains('min')?'展開':'收合'};lab();
mb.addEventListener('click',()=>{B.classList.toggle('min');set('md_note_min',B.classList.contains('min')?'1':'0');lab();
if(B.style.left)place(parseFloat(B.style.left),parseFloat(B.style.top))});
restore();addEventListener('resize',()=>{if(B.style.left)place(parseFloat(B.style.left),parseFloat(B.style.top))});
let d=null;
hd.addEventListener('pointerdown',e=>{if(e.target.tagName==='BUTTON')return;const r=B.getBoundingClientRect();
d=[e.clientX-r.left,e.clientY-r.top];hd.setPointerCapture(e.pointerId);e.preventDefault()});
hd.addEventListener('pointermove',e=>{if(d)place(e.clientX-d[0],e.clientY-d[1])});
const up=()=>{if(!d)return;d=null;set('md_note_pos',JSON.stringify([parseFloat(B.style.left),parseFloat(B.style.top)]))};
hd.addEventListener('pointerup',up);hd.addEventListener('pointercancel',up);
let wait=null;
function done(){clearTimeout(wait);T.value='';set('md_note_draft','');H.textContent='已寫入';setTimeout(()=>{H.textContent=''},4000)}
addEventListener('message',e=>{if(e.origin===S&&e.data&&e.data.nb==='ok')done()});
T.addEventListener('keydown',e=>{if(!(e.key==='Enter'&&(e.metaKey||e.ctrlKey))||e.isComposing)return;
e.preventDefault();const text=T.value.trim();if(!text)return;
if(location.protocol!=='https:'){H.textContent='寫入中';
fetch(S+'/notebook',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})})
.then(r=>r.json()).then(j=>{if(j.ok)done();else throw 0}).catch(()=>{H.textContent='未寫入，內容保留'});return}
const q=encodeURIComponent(text);
if(q.length>60000){H.textContent='內容過長';return}
const w=window.open(S+'/nb?text='+q,'mdnb','width=380,height=170');
if(!w){H.textContent='請允許彈出視窗';return}
H.textContent='寫入中';clearTimeout(wait);
wait=setTimeout(()=>{H.textContent='未寫入，內容保留'},5000)});
})();"""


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
