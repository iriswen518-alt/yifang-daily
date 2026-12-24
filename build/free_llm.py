#!/usr/bin/env python3
"""免費模型共用呼叫（零 Claude 用量）— 2026-11-08 建，取代 morning_board 排程裡的 `claude -p`。

chat(prompt, system=None) -> str：
  1) prompt 小（< GROQ_MAX_CHARS 字元）→ 先試 Groq（gpt-oss-120b → gpt-oss-20b → qwen3.6-27b，各有獨立每日配額）
  2) prompt 大或 Groq 全失敗 → Gemini 2.5-flash 免費層（~/scripts/.env 的 GEMINI_API_KEY）
回傳純文字；各呼叫端原本的 JSON 解析（容許 ```json 圍欄）照用。
"""
import os
import re
import sys
import time

import requests

HOME = os.path.expanduser("~")
GROQ_KEY_FILE = os.path.join(HOME, ".groq_key")
ENV_FILE = os.path.join(HOME, "scripts", ".env")
GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.6-27b"]
# 免費層 TPM 約 8000（prompt+completion 合計）；中文約 1 字 1 token，保守門檻
GROQ_MAX_CHARS = 9000
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def _log(msg):
    print(f"[free_llm] {msg}", file=sys.stderr, flush=True)


def _gemini_key():
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key and os.path.exists(ENV_FILE):
        for line in open(ENV_FILE, encoding="utf-8"):
            m = re.match(r"\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*['\"]?([^'\"\s]+)", line)
            if m:
                key = m.group(1)
    if not key:
        raise RuntimeError("找不到 GEMINI_API_KEY（~/scripts/.env）")
    return key


def _groq(prompt, system, max_tokens):
    key = open(GROQ_KEY_FILE).read().strip()
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    for model in GROQ_MODELS:
        body = {"model": model, "messages": msgs, "temperature": 0.3, "max_completion_tokens": max_tokens}
        body["reasoning_effort"] = "low" if "gpt-oss" in model else "none"
        for attempt in range(4):
            try:
                r = requests.post("https://api.groq.com/openai/v1/chat/completions", json=body, timeout=180,
                                  headers={"Authorization": f"Bearer {key}", "User-Agent": UA})
            except requests.RequestException as e:
                _log(f"groq {model} 連線錯誤，30s 後重試：{str(e)[:100]}")
                time.sleep(30)
                continue
            if r.status_code == 200:
                text = (r.json()["choices"][0]["message"].get("content") or "").strip()
                if text:
                    _log(f"groq ok ({model})")
                    return text
                break
            msg = r.text[:300]
            if "per day" in msg or "TPD" in msg or r.status_code == 413 or "too large" in msg.lower():
                _log(f"groq {model} 配額/長度不足，換下一個：{msg[:120]}")
                break
            if r.status_code == 429 and attempt < 3:
                m = re.search(r"try again in ([0-9.]+)s", msg)
                time.sleep(float(m.group(1)) + 5 if m else 65)
                continue
            _log(f"groq {model} HTTP {r.status_code}：{msg[:120]}")
            break
    raise RuntimeError("Groq 全部模型失敗")


def _gemini(prompt, system, retries=4, grounding=False):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={_gemini_key()}"
    payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.3}}
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    if grounding:
        payload["tools"] = [{"google_search": {}}]  # Google 搜尋即時查證（免費層有每日次數）
    last = ""
    for attempt in range(retries):
        try:
            r = requests.post(url, json=payload, timeout=300, headers={"User-Agent": UA})
        except requests.RequestException as e:
            last = str(e)[:200]
            time.sleep(15 * (attempt + 1))
            continue
        if r.status_code == 200:
            cands = r.json().get("candidates", [])
            parts = cands[0].get("content", {}).get("parts", []) if cands else []
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                _log(f"gemini ok ({GEMINI_MODEL})")
                return text
            last = "empty response"
        else:
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code not in (429, 500, 503):
                break
        time.sleep(30 if "429" in last else 8)
    raise RuntimeError(f"Gemini 失敗：{last}")


def chat(prompt, system=None, max_tokens=6000, web=False):
    """web=True：需要查最新資料 → 直接用 Gemini＋Google 搜尋（Groq 無聯網）。"""
    if web:
        return _gemini(prompt, system, grounding=True)
    if len(prompt) < GROQ_MAX_CHARS:
        try:
            return _groq(prompt, system, max_tokens)
        except Exception as e:
            _log(f"Groq 失敗，改用 Gemini：{e}")
    else:
        _log(f"prompt {len(prompt)} 字元超過 Groq 免費層，直接用 Gemini")
    return _gemini(prompt, system)


if __name__ == "__main__":
    print(chat(sys.argv[1] if len(sys.argv) > 1 else "用一句繁體中文回答：1+1=?"))
