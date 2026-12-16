"""데이터 수집 → 분석 → docs/data/latest.json 저장 → 텔레그램 알림.

사용법:
  python scripts/main.py            # 일반 업데이트 (시그널 변화 시 알림)
  python scripts/main.py --brief    # 아침 브리핑 알림 발송
  python scripts/main.py --offline tests/fixtures  # 저장된 CSV로 테스트 (네트워크 없이)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
import analysis  # noqa: E402
import sources  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data"
KST = ZoneInfo("Asia/Seoul")
TROY_OZ_G = 31.1035


def log(*a):
    print("[stock-app]", *a, flush=True)


# ---------------------------------------------------------------- 수집
def load_prices(tickers: list[str], offline: Path | None) -> dict[str, pd.DataFrame]:
    out = {}
    for t in tickers:
        try:
            if offline:
                f = offline / (t.replace("^", "_").replace("=", "_").replace(".", "_") + ".csv")
                out[t] = pd.read_csv(f, index_col=0, parse_dates=True)
            else:
                out[t] = sources.fetch_history(t)
        except Exception as e:  # 한 종목 실패가 전체를 멈추지 않게
            log(f"시세 실패 {t}: {e}")
    return out


def pct(df: pd.DataFrame, n: int) -> float | None:
    if df is None or len(df) <= n:
        return None
    return float((df["close"].iloc[-1] / df["close"].iloc[-1 - n] - 1) * 100)


def macro_snapshot(cfg: dict, px: dict) -> list[dict]:
    rows = []
    for ind in cfg["indicators"]:
        df = px.get(ind["ticker"])
        if df is None or df.empty:
            continue
        c = df["close"]
        sma200 = c.rolling(200).mean().iloc[-1]
        rows.append({**ind, "price": float(c.iloc[-1]), "change_pct": pct(df, 1), "change_5d": pct(df, 5),
                     "change_20d": pct(df, 20), "date": df.index[-1].strftime("%Y-%m-%d"),
                     "above_sma200": None if np.isnan(sma200) else bool(c.iloc[-1] > sma200),
                     "spark": [round(float(x), 2) for x in c.tail(60)]})
    return rows


# ---------------------------------------------------------------- 외부 요인 → 점수
def external_factors(asset: dict, px: dict, fin: dict | None, news: list[dict], ctx: dict) -> tuple[list, list]:
    S, L = [], []
    g = asset["group"]
    sox, krw, dxy, tnx, vix = (px.get(t) for t in ("^SOX", "KRW=X", "DX-Y.NYB", "^TNX", "^VIX"))

    if g == "kr_semi" and sox is not None:
        r = pct(sox, 1)
        if r is not None and abs(r) >= 2:
            S.append({"pts": 10 if r > 0 else -10, "text": f"간밤 미국 반도체지수(SOX) {r:+.1f}% — 오늘 한국 반도체 {'우호' if r > 0 else '부담'}"})
        c = sox["close"]
        if len(c) > 200:
            up = c.iloc[-1] > c.rolling(200).mean().iloc[-1]
            L.append({"pts": 10 if up else -10, "text": f"SOX 200일선 {'위' if up else '아래'} — 글로벌 반도체 업황 {'확장' if up else '둔화'} 국면"})
    if g in ("kr_semi", "kr_index") and krw is not None:
        r = pct(krw, 5)
        if r is not None and abs(r) >= 1.5:
            S.append({"pts": -5 if r > 0 else 5, "text": f"원/달러 5일 {r:+.1f}% — 외국인 {'매도' if r > 0 else '매수'} 압력"})
    if g == "metal":
        if dxy is not None and len(dxy) > 50:
            c = dxy["close"]
            above, rising = c.iloc[-1] > c.rolling(50).mean().iloc[-1], pct(dxy, 20) or 0
            if not above and rising < 0:
                L.append({"pts": 10, "text": f"달러 약세 추세 (20일 {rising:+.1f}%) — 귀금속 우호"})
            elif above and rising > 0:
                L.append({"pts": -10, "text": f"달러 강세 추세 (20일 {rising:+.1f}%) — 귀금속 부담"})
        if tnx is not None and len(tnx) > 20:
            ch = float(tnx["close"].iloc[-1] - tnx["close"].iloc[-21])
            if abs(ch) >= 0.2:
                L.append({"pts": -5 if ch > 0 else 5, "text": f"미 10년물 금리 한 달 {ch:+.2f}%p — 금 보유 기회비용 {'증가' if ch > 0 else '감소'}"})
        gsr = ctx.get("gold_silver_ratio")
        if asset["id"] == "silver" and gsr:
            if gsr["value"] >= 85:
                L.append({"pts": 5, "text": f"금/은 비율 {gsr['value']:.0f} — 금 대비 은이 역사적으로 저평가"})
            elif gsr["value"] <= 65:
                L.append({"pts": -5, "text": f"금/은 비율 {gsr['value']:.0f} — 금 대비 은이 고평가"})
    if g in ("us_index", "kr_index") and vix is not None:
        v = float(vix["close"].iloc[-1])
        if v >= 30:
            S.append({"pts": 15, "text": f"VIX {v:.0f} — 극단적 공포, 역발상 분할매수 구간"})
        elif v >= 25:
            S.append({"pts": 8, "text": f"VIX {v:.0f} — 공포 확대, 분할매수 관점"})
        elif v <= 13:
            S.append({"pts": -5, "text": f"VIX {v:.0f} — 시장 낙관 과다, 방심 주의"})
    if fin:
        y = fin.get("op_yoy")
        if y is not None and abs(y) >= 20:
            L.append({"pts": 15 if y > 0 else -15, "text": f"{fin['period']} 영업이익 전년비 {y:+.0f}% — 실적 {'개선' if y > 0 else '악화'}"})
    if len(news) >= 3:
        avg = float(np.mean([n["sentiment"] for n in news]))
        pts = int(np.clip(round(avg * 15), -10, 10))
        if pts:
            S.append({"pts": pts, "text": f"최근 3일 뉴스 분위기 {'긍정' if pts > 0 else '부정'} (헤드라인 {len(news)}건 분석)"})
    return S, L


# ---------------------------------------------------------------- 알림
def send_telegram(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        log("텔레그램 미설정 — 메시지 출력만:\n" + text)
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
                      timeout=20)
    if r.status_code != 200:
        log("텔레그램 실패:", r.status_code, r.text[:200])


def app_url() -> str:
    if os.environ.get("APP_URL"):
        return os.environ["APP_URL"]
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner.lower()}.github.io/{name}/"
    return ""


def fmt_price(p: float, cur: str) -> str:
    return f"{p:,.0f}원" if cur == "KRW" else f"{p:,.2f}" if cur == "PT" else f"${p:,.2f}"


TONE_ICON = {"buy": "🔴", "sell": "🔵", "hold": "⚪"}  # 한국식: 빨강=매수/상승, 파랑=매도/하락


def build_alerts(result: dict, state: dict, now: dt.datetime) -> list[str]:
    msgs = []
    today = now.strftime("%Y-%m-%d")
    for a in result["assets"]:
        if "error" in a:
            continue
        key = a["id"]
        st = state.setdefault(key, {})
        for hz, hz_name in (("short", "단기"), ("long", "중장기")):
            act = a[hz]["action"]
            prev = st.get(f"{hz}_tone")
            last_t = st.get(f"{hz}_alert_at")
            cooled = not last_t or (now - dt.datetime.fromisoformat(last_t)).total_seconds() > 3 * 3600
            if prev is not None and prev != act["tone"] and cooled:
                reasons = "\n".join(f"  · {html.escape(r['text'])}" for r in a[hz]["reasons"][:3])
                lv = a["levels"]
                extra = ""
                if act["tone"] == "buy":
                    z = lv["buy_zones"]
                    extra = f"\n  분할매수: {fmt_price(z[0], a['currency'])} / {fmt_price(z[1], a['currency'])} / {fmt_price(z[2], a['currency'])}"
                elif act["tone"] == "sell":
                    tp = lv["take_profit"]
                    extra = f"\n  익절 참고: {fmt_price(tp[0], a['currency'])} / {fmt_price(tp[1], a['currency'])}"
                msgs.append(f"{TONE_ICON[act['tone']]} <b>{html.escape(a['name'])}</b> {hz_name} 시그널 → <b>{act['label']}</b> "
                            f"({a[hz]['score']:+.0f}점)\n  현재가 {fmt_price(a['price'], a['currency'])} ({a['change_pct']:+.2f}%)"
                            f"{extra}\n{reasons}")
                st[f"{hz}_alert_at"] = now.isoformat()
            if prev is None or cooled or prev == act["tone"]:
                st[f"{hz}_tone"] = act["tone"]
        if a.get("holding") and abs(a["change_pct"]) >= 4 and st.get("move_alert_day") != today:
            up = a["change_pct"] > 0
            msgs.append(f"{'🚀' if up else '⚠️'} <b>{html.escape(a['name'])}</b> {a['change_pct']:+.2f}% {'급등' if up else '급락'} "
                        f"— {fmt_price(a['price'], a['currency'])}\n  RSI {a['rsi']:.0f}, 단기 {a['short']['action']['label']}")
            st["move_alert_day"] = today
        seen = set(st.get("seen_disclosures", []))
        for dsc in a.get("disclosures", []):
            if dsc["rcept_no"] not in seen and st.get("seen_disclosures") is not None:
                msgs.append(f"📢 <b>{html.escape(a['name'])}</b> 공시: <a href=\"{dsc['link']}\">{html.escape(dsc['title'])}</a>")
        st["seen_disclosures"] = [d["rcept_no"] for d in a.get("disclosures", [])][:30]
    return msgs


def build_brief(result: dict) -> str:
    m = {x["id"]: x for x in result["macro"]}
    lines = [f"☀️ <b>오늘의 시장 브리핑</b> ({result['updated_kst'][:10]})", ""]
    lines.append("<b>🌙 간밤 미국</b>")
    for k in ("gspc", "ixic", "sox", "nvda", "mu"):
        if k in m and m[k]["change_pct"] is not None:
            c = m[k]["change_pct"]
            lines.append(f"  {'🔺' if c > 0 else '🔻'} {m[k]['name']} {c:+.2f}%")
    lines.append("")
    lines.append("<b>🌡️ 체온계</b>")
    for k in ("vix", "tnx", "dxy", "usdkrw"):
        if k in m:
            lines.append(f"  {m[k]['name']} {m[k]['price']:,.2f} ({m[k]['change_pct'] or 0:+.2f}%)")
    mt = result.get("metals") or {}
    if mt.get("gold_krw_g"):
        lines.append(f"  금 1g 원화 환산 {mt['gold_krw_g']:,.0f}원 · 금/은 비율 {mt['gold_silver_ratio']['value']:.1f}")
    lines.append("")
    lines.append(f"<b>🧭 시장 판단</b>: {result['regime']['label']} — {html.escape(result['regime']['text'])}")
    lines.append("")
    lines.append("<b>💼 내 자산 시그널</b>")
    for a in result["assets"]:
        if "error" in a or not a.get("holding"):
            continue
        s, l = a["short"], a["long"]
        lines.append(f"  {TONE_ICON[s['action']['tone']]} <b>{html.escape(a['name'])}</b> 단기 {s['action']['label']}({s['score']:+.0f}) · "
                     f"중장기 {l['action']['label']}({l['score']:+.0f})")
        if s["reasons"]:
            lines.append(f"     └ {html.escape(s['reasons'][0]['text'])}")
    if app_url():
        lines += ["", f"<a href=\"{app_url()}\">📱 앱에서 자세히 보기</a>"]
    return "\n".join(lines)


def market_regime(px: dict) -> dict:
    vix, spx = px.get("^VIX"), px.get("^GSPC")
    v = float(vix["close"].iloc[-1]) if vix is not None else None
    above = None
    if spx is not None and len(spx) > 200:
        above = bool(spx["close"].iloc[-1] > spx["close"].rolling(200).mean().iloc[-1])
    if v is not None and v >= 30:
        return {"code": "fear", "label": "😱 공포", "text": f"VIX {v:.0f}. 변동성 극대화 — 신규 매수는 소액 분할로, 바닥은 아무도 모른다."}
    if above is False:
        return {"code": "bear", "label": "🧊 약세장", "text": "S&P500이 200일선 아래. 현금 비중을 높이고 반등은 비중 축소 기회로."}
    if v is not None and v >= 20:
        return {"code": "caution", "label": "🌫️ 경계", "text": f"VIX {v:.0f}. 추세는 살아있지만 흔들림 주의 — 레버리지 자제."}
    if v is not None and v <= 13:
        return {"code": "euphoria", "label": "🔥 과열 경계", "text": f"VIX {v:.0f}. 모두가 낙관할 때 — 신규 진입은 눌림목에서만."}
    return {"code": "bull", "label": "☀️ 강세장", "text": "지수가 200일선 위, 변동성 안정. 추세 추종 유효 — 눌림목 매수 전략."}


def clean(o):
    """NaN/inf → null, numpy 타입 → 파이썬 타입 (JSON 안전)."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if not np.isfinite(o) else round(float(o), 4)
    return o


# ---------------------------------------------------------------- 메인
def run(brief: bool, offline: Path | None, no_alert: bool) -> dict:
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    now = dt.datetime.now(KST)
    tickers = [a["ticker"] for a in cfg["assets"]] + [i["ticker"] for i in cfg["indicators"]]
    px = load_prices(list(dict.fromkeys(tickers)), offline)
    dart_key = os.environ.get("DART_API_KEY")

    ctx: dict = {}
    metals = {}
    gold, silver, krw = px.get("GC=F"), px.get("SI=F"), px.get("KRW=X")
    if gold is not None and silver is not None:
        ratio = (gold["close"] / silver["close"]).dropna()
        pctile = float((ratio < ratio.iloc[-1]).mean() * 100)
        metals["gold_silver_ratio"] = {"value": float(ratio.iloc[-1]), "percentile_5y": round(pctile, 0),
                                       "spark": [round(float(x), 2) for x in ratio.tail(260)]}
        ctx["gold_silver_ratio"] = metals["gold_silver_ratio"]
    if gold is not None and krw is not None:
        j = pd.concat([gold["close"], krw["close"]], axis=1, keys=["g", "fx"]).ffill().dropna()
        krw_g = j["g"] * j["fx"] / TROY_OZ_G
        metals["gold_krw_g"] = float(krw_g.iloc[-1])
        if len(j) > 21:  # 원화 금 수익률 = 달러 금 수익률 + 환율 효과
            g1 = (j["g"].iloc[-1] / j["g"].iloc[-22] - 1) * 100
            f1 = (j["fx"].iloc[-1] / j["fx"].iloc[-22] - 1) * 100
            t1 = (krw_g.iloc[-1] / krw_g.iloc[-22] - 1) * 100
            metals["gold_1m"] = {"usd": round(g1, 2), "fx": round(f1, 2), "krw": round(t1, 2)}

    assets = []
    for a in cfg["assets"]:
        df = px.get(a["ticker"])
        if df is None or len(df) < 60:
            assets.append({**a, "error": "시세를 불러오지 못했습니다"})
            continue
        news, fin, disc = [], None, []
        if not offline:
            try:
                news = sources.fetch_news(a["news_query"])
            except Exception as e:
                log(f"뉴스 실패 {a['name']}: {e}")
            if dart_key and a.get("dart_corp"):
                try:
                    disc = sources.fetch_disclosures(dart_key, a["dart_corp"])
                    fin = sources.fetch_financials(dart_key, a["dart_corp"])
                except Exception as e:
                    log(f"DART 실패 {a['name']}: {e}")
        es, el = external_factors(a, px, fin, news, ctx)
        try:
            res = analysis.analyze(df, a.get("holding", False), cfg["signal"], es, el)
        except Exception:
            traceback.print_exc()
            assets.append({**a, "error": "분석 오류"})
            continue
        assets.append({**a, **res, "news": news, "financials": fin, "disclosures": disc})

    result = {
        "updated": now.isoformat(), "updated_kst": now.strftime("%Y-%m-%d %H:%M"),
        "regime": market_regime(px), "macro": macro_snapshot(cfg, px), "metals": metals, "assets": assets,
        "has_dart": bool(dart_key),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "latest.json").write_text(json.dumps(clean(result), ensure_ascii=False, separators=(",", ":")),
                                     encoding="utf-8")

    state_f = OUT / "state.json"
    state = json.loads(state_f.read_text()) if state_f.exists() else {}
    msgs = build_alerts(result, state, now)
    state_f.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    if not no_alert:
        if brief:
            send_telegram(build_brief(result))
        for m in msgs:
            send_telegram(m)
    log(f"완료: 자산 {len(assets)}개, 알림 {len(msgs)}건")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--offline", type=Path)
    ap.add_argument("--no-alert", action="store_true")
    args = ap.parse_args()
    run(args.brief, args.offline, args.no_alert)
