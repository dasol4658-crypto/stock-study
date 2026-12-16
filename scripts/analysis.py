"""기술적 지표, 단기/중장기 점수, 매매 구간, 백테스트.

점수는 -100 ~ +100. 각 항목이 점수를 더하거나 빼고, 그 이유를 한 줄로 남긴다.
백테스트는 '기술적 항목만'으로 과거 매일의 점수를 다시 계산해서,
시그널이 났던 날 이후 N일 수익률을 집계한다 (뉴스·외부지표는 과거 재현 불가라 제외).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------- 지표
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c = d["close"]
    for n in (5, 20, 50, 60, 120, 200):
        d[f"sma{n}"] = c.rolling(n).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["rsi"] = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    d["rsi"] = d["rsi"].fillna(100)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    d["macd"] = ema12 - ema26
    d["macd_signal"] = d["macd"].ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_signal"]
    std20 = c.rolling(20).std()
    d["bb_up"], d["bb_dn"] = d["sma20"] + 2 * std20, d["sma20"] - 2 * std20
    d["pct_b"] = (c - d["bb_dn"]) / (d["bb_up"] - d["bb_dn"])
    tr = pd.concat([d["high"] - d["low"], (d["high"] - c.shift()).abs(), (d["low"] - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    vol_avg = d["volume"].rolling(20).mean()
    d["vol_ratio"] = np.where(vol_avg > 0, d["volume"] / vol_avg, np.nan)
    d["ret1"] = c.pct_change() * 100
    d["ret5"] = c.pct_change(5) * 100
    d["mom_12_1"] = (c.shift(21) / c.shift(252) - 1) * 100
    d["high52"] = c.rolling(252, min_periods=120).max()
    d["low52"] = c.rolling(252, min_periods=120).min()
    d["sma200_slope"] = (d["sma200"] / d["sma200"].shift(20) - 1) * 100
    d["sma20_slope"] = (d["sma20"] / d["sma20"].shift(5) - 1) * 100
    golden = (d["sma50"] > d["sma200"]).astype(int)
    d["cross_days"] = _days_since_change(golden)
    d["golden"] = golden
    macd_up = (d["macd_hist"] > 0).astype(int)
    d["macd_cross_days"] = _days_since_change(macd_up)
    return d


def _days_since_change(s: pd.Series) -> pd.Series:
    grp = (s != s.shift()).cumsum()
    return s.groupby(grp).cumcount()


# ---------------------------------------------------------------- 점수 (벡터)
def _w(cond, pts):
    return np.where(cond.fillna(False) if isinstance(cond, pd.Series) else cond, pts, 0)


def short_components(d: pd.DataFrame) -> pd.DataFrame:
    c = d["close"]
    out = pd.DataFrame(index=d.index)
    r = d["rsi"]
    out["rsi"] = _w(r < 30, 25) + _w((r >= 30) & (r < 40), 10) + _w((r > 65) & (r <= 75), -10) \
        + _w((r > 75) & (r <= 82), -25) + _w(r > 82, -35)
    fresh = d["macd_cross_days"] <= 3
    out["macd"] = _w(fresh & (d["macd_hist"] > 0), 20) + _w(fresh & (d["macd_hist"] < 0), -20) \
        + _w(~fresh & (d["macd_hist"] > d["macd_hist"].shift()), 5) + _w(~fresh & (d["macd_hist"] < d["macd_hist"].shift()), -5)
    pb = d["pct_b"]
    out["bollinger"] = _w(pb < 0, 15) + _w((pb >= 0) & (pb < 0.1), 8) + _w(pb > 1, -15) + _w((pb <= 1) & (pb > 0.9), -8)
    out["trend20"] = _w((c > d["sma20"]) & (d["sma20_slope"] > 0), 10) + _w((c < d["sma20"]) & (d["sma20_slope"] < 0), -10)
    surge = d["vol_ratio"] > 2
    out["volume"] = _w(surge & (d["ret1"] > 0), 10) + _w(surge & (d["ret1"] < 0), -10)
    out["swing"] = _w(d["ret5"] < -8, 10) + _w(d["ret5"] > 12, -10)
    return out


def long_components(d: pd.DataFrame) -> pd.DataFrame:
    c = d["close"]
    out = pd.DataFrame(index=d.index)
    out["sma200"] = _w(c > d["sma200"], 20) + _w(c < d["sma200"], -20)
    recent = d["cross_days"] <= 10
    out["cross"] = _w(d["golden"] == 1, 15) + _w(d["golden"] == 0, -15) + _w(recent & (d["golden"] == 1), 10) \
        + _w(recent & (d["golden"] == 0), -10)
    out["slope200"] = _w(d["sma200_slope"] > 0.5, 10) + _w(d["sma200_slope"] < -0.5, -10)
    gap = (c / d["sma200"] - 1) * 100
    out["stretch"] = _w(gap > 35, -15) + _w((gap > 25) & (gap <= 35), -8) + _w(gap < -25, 10)
    out["momentum"] = _w(d["mom_12_1"] > 10, 10) + _w(d["mom_12_1"] < -10, -10)
    dd = (c / d["high52"] - 1) * 100
    out["drawdown"] = _w((dd < -30) & (d["golden"] == 1), 10)
    return out


# ---------------------------------------------------------------- 최신 시점 해설
def _fmt(x, nd=1):
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.{nd}f}"


def short_reasons(last: pd.Series, comp: pd.Series) -> list[dict]:
    R = []
    add = lambda k, t: R.append({"pts": int(comp[k]), "text": t}) if comp[k] else None
    r = last["rsi"]
    add("rsi", f"RSI {r:.0f}: " + ("과매도 구간 — 기술적 반등 가능성" if r < 40 else "과열 구간 — 단기 차익실현 매물 주의"))
    if comp["macd"]:
        if last["macd_cross_days"] <= 3:
            add("macd", "MACD " + ("골든크로스 발생 (상승 전환 신호)" if last["macd_hist"] > 0 else "데드크로스 발생 (하락 전환 신호)"))
        else:
            add("macd", "MACD 히스토그램 " + ("확대 — 상승 탄력 강화" if comp["macd"] > 0 else "축소 — 탄력 약화"))
    add("bollinger", f"볼린저밴드 %B {last['pct_b']:.2f}: " + ("하단 이탈/근접 — 반등 대기 구간" if last["pct_b"] < 0.5 else "상단 돌파/근접 — 과열"))
    add("trend20", "20일선 " + ("위에서 우상향 — 단기 추세 양호" if comp["trend20"] > 0 else "아래에서 우하향 — 단기 추세 약세"))
    add("volume", f"거래량 평소의 {last['vol_ratio']:.1f}배 " + ("동반 상승 — 매수세 유입" if comp["volume"] > 0 else "동반 하락 — 투매 출현"))
    add("swing", f"5일간 {last['ret5']:+.1f}% " + ("급락 — 단기 낙폭과대" if comp["swing"] > 0 else "급등 — 단기 과열"))
    return R


def long_reasons(last: pd.Series, comp: pd.Series) -> list[dict]:
    R = []
    add = lambda k, t: R.append({"pts": int(comp[k]), "text": t}) if comp[k] else None
    gap = (last["close"] / last["sma200"] - 1) * 100
    add("sma200", f"200일선 {'위' if gap > 0 else '아래'} ({gap:+.1f}%) — 장기 추세 {'상승' if gap > 0 else '하락'}")
    if last["cross_days"] <= 10:
        add("cross", f"50/200일선 {'골든크로스' if last['golden'] else '데드크로스'} {int(last['cross_days'])}일 전 발생")
    else:
        add("cross", f"50일선이 200일선 {'위 (정배열)' if last['golden'] else '아래 (역배열)'}")
    add("slope200", f"200일선 기울기 {last['sma200_slope']:+.1f}%/월 — 장기 추세 {'강화' if comp['slope200'] > 0 else '약화'}")
    add("stretch", f"200일선 대비 {gap:+.0f}% " + ("이격 과다 — 추격매수 자제, 분할 익절 고려" if comp["stretch"] < 0 else "과도한 하락 — 장기 저가 매수 관점"))
    add("momentum", f"12개월 모멘텀 {last['mom_12_1']:+.0f}%")
    add("drawdown", f"52주 고점 대비 {(last['close'] / last['high52'] - 1) * 100:.0f}% 조정 — 상승추세 속 눌림목")
    return R


# ---------------------------------------------------------------- 판정과 가격 구간
def action(score: float, holding: bool, strong: int = 40, normal: int = 15) -> dict:
    if score >= strong:
        return {"code": "strong_buy", "label": "적극 매수", "tone": "buy"}
    if score >= normal:
        return {"code": "buy", "label": "추가 매수" if holding else "매수", "tone": "buy"}
    if score <= -strong:
        return {"code": "strong_sell", "label": "비중 축소" if holding else "매도", "tone": "sell"}
    if score <= -normal:
        return {"code": "sell", "label": "일부 익절" if holding else "매수 보류", "tone": "sell"}
    return {"code": "hold", "label": "보유 유지" if holding else "관망", "tone": "hold"}


def levels(last: pd.Series) -> dict:
    p, atr = float(last["close"]), float(last["atr"])
    support = [float(x) for x in (last["sma20"], last["sma60"], last["bb_dn"]) if pd.notna(x) and x < p]
    buy1 = p - 0.5 * atr
    buy2 = max([s for s in support if s < buy1] or [p - 1.5 * atr])
    buy3 = min(buy2 - atr, float(last["sma120"]) if pd.notna(last["sma120"]) and last["sma120"] < buy2 else buy2 - atr)
    long_stop = float(last["sma200"]) * 0.97 if pd.notna(last["sma200"]) and last["sma200"] < p else p - 4 * atr
    return {
        "price": p, "atr": atr, "atr_pct": atr / p * 100,
        "buy_zones": [buy1, buy2, buy3],
        "short_target": p + 2 * atr, "short_stop": p - 2 * atr,
        "take_profit": [p + 1.5 * atr, p + 3 * atr],
        "long_stop": long_stop,
        "bb_up": float(last["bb_up"]), "bb_dn": float(last["bb_dn"]),
    }


# ---------------------------------------------------------------- 백테스트
def backtest(d: pd.DataFrame, score: pd.Series, horizon: int, normal: int = 15) -> dict:
    fwd = (d["close"].shift(-horizon) / d["close"] - 1) * 100
    valid = fwd.notna() & score.notna() & d["sma200"].notna()
    s, f = score[valid], fwd[valid]
    # 같은 시그널이 연달아 나온 날은 첫날만 센다 (중복 표본 방지)
    buy_raw, sell_raw = s >= normal, s <= -normal
    buy = buy_raw & ~buy_raw.shift(fill_value=False)
    sell = sell_raw & ~sell_raw.shift(fill_value=False)

    def stat(mask, up_is_hit):
        n = int(mask.sum())
        if n == 0:
            return {"n": 0, "hit": None, "avg": None}
        x = f[mask]
        hit = (x > 0).mean() if up_is_hit else (x < 0).mean()
        return {"n": n, "hit": round(float(hit) * 100, 1), "avg": round(float(x.mean()), 2)}

    return {
        "horizon": horizon,
        "base_up": round(float((f > 0).mean()) * 100, 1) if len(f) else None,
        "base_avg": round(float(f.mean()), 2) if len(f) else None,
        "buy": stat(buy, True),
        "sell": stat(sell, False),
    }


def analyze(df: pd.DataFrame, holding: bool, cfg: dict, extra_short: list[dict] | None = None,
            extra_long: list[dict] | None = None) -> dict:
    """extra_*: 뉴스/선행지표/재무 등 외부 요인 [{pts, text}]"""
    d = add_indicators(df)
    sc, lc = short_components(d), long_components(d)
    s_hist, l_hist = sc.sum(axis=1).clip(-100, 100), lc.sum(axis=1).clip(-100, 100)
    s_hist[d["sma20"].isna()] = np.nan
    l_hist[d["sma200"].isna()] = np.nan
    last = d.iloc[-1]
    s_reasons = short_reasons(last, sc.iloc[-1]) + (extra_short or [])
    l_reasons = long_reasons(last, lc.iloc[-1]) + (extra_long or [])
    s_score = float(np.clip(sum(r["pts"] for r in s_reasons), -100, 100))
    l_score = float(np.clip(sum(r["pts"] for r in l_reasons), -100, 100))
    st, nm = cfg["strong"], cfg["normal"]
    tail = d.tail(260)

    def series(col, nd=2):
        return [None if pd.isna(v) else round(float(v), nd) for v in tail[col]]

    return {
        "date": d.index[-1].strftime("%Y-%m-%d"),
        "price": float(last["close"]),
        "change_pct": float(last["ret1"]) if pd.notna(last["ret1"]) else 0.0,
        "ret5": float(last["ret5"]) if pd.notna(last["ret5"]) else None,
        "from_high52": float((last["close"] / last["high52"] - 1) * 100) if pd.notna(last["high52"]) else None,
        "rsi": round(float(last["rsi"]), 1),
        "short": {"score": s_score, "action": action(s_score, holding, st, nm),
                  "reasons": sorted(s_reasons, key=lambda r: -abs(r["pts"])),
                  "backtest": backtest(d, s_hist, cfg["short_horizon_days"], nm)},
        "long": {"score": l_score, "action": action(l_score, holding, st, nm),
                 "reasons": sorted(l_reasons, key=lambda r: -abs(r["pts"])),
                 "backtest": backtest(d, l_hist, cfg["long_horizon_days"], nm)},
        "levels": levels(last),
        "chart": {
            "dates": [x.strftime("%Y-%m-%d") for x in tail.index],
            "close": series("close"), "sma20": series("sma20"), "sma60": series("sma60"), "sma200": series("sma200"),
            "short_score": [None if pd.isna(v) else int(v) for v in s_hist.tail(260)],
        },
    }
