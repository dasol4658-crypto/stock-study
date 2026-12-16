"""무료 데이터 소스: Yahoo Finance 시세, 구글 뉴스 RSS, 오픈DART."""
from __future__ import annotations

import datetime as dt
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (stock-study-app)"}
TIMEOUT = 20


def _get(url: str, params: dict | None = None, retries: int = 3) -> requests.Response:
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code} {url}")
        except requests.RequestException as e:  # 네트워크 오류는 재시도
            last = e
        time.sleep(1.5 * (i + 1))
    raise last  # type: ignore[misc]


# ---------------------------------------------------------------- 시세
def fetch_history(ticker: str, rng: str = "5y") -> pd.DataFrame:
    """일봉 OHLCV. 장중이면 마지막 행이 현재가를 반영한다."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker)}"
    data = _get(url, {"range": rng, "interval": "1d", "includePrePost": "false"}).json()
    res = data["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    tz = res["meta"].get("exchangeTimezoneName", "UTC")
    idx = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(tz).normalize().tz_localize(None)
    df = pd.DataFrame(
        {"open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"], "volume": q["volume"]},
        index=idx,
    )
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["close"])
    df["volume"] = df["volume"].fillna(0)
    for c in ("open", "high", "low"):
        df[c] = df[c].fillna(df["close"])
    meta = res["meta"]
    df.attrs["price"] = meta.get("regularMarketPrice")
    df.attrs["market_time"] = meta.get("regularMarketTime")
    return df


# ---------------------------------------------------------------- 뉴스
POS = ["상승", "급등", "강세", "호실적", "최대", "신고가", "사상 최고", "수주", "상향", "흑자", "개선", "돌파",
       "반등", "기대", "증가", "호재", "서프라이즈", "회복", "매수", "순매수", "훈풍", "랠리", "성장", "확대"]
NEG = ["하락", "급락", "약세", "부진", "적자", "하향", "우려", "리스크", "쇼크", "악재", "둔화", "최저", "손실",
       "규제", "경고", "매도", "순매도", "폭락", "감소", "위기", "관세", "제재", "축소", "충격"]


def score_headline(title: str) -> int:
    p = sum(1 for w in POS if w in title)
    n = sum(1 for w in NEG if w in title)
    return (p > n) - (n > p)


def fetch_news(query: str, limit: int = 12) -> list[dict]:
    url = f"https://news.google.com/rss/search?q={quote(query + ' when:3d')}&hl=ko&gl=KR&ceid=KR:ko"
    root = ET.fromstring(_get(url).content)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        source = it.findtext("source") or ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        pub = it.findtext("pubDate") or ""
        try:
            pub_iso = dt.datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=dt.timezone.utc).isoformat()
        except ValueError:
            pub_iso = pub
        items.append({"title": title, "link": it.findtext("link"), "source": source,
                      "published": pub_iso, "sentiment": score_headline(title)})
        if len(items) >= limit:
            break
    return items


# ---------------------------------------------------------------- DART
DART = "https://opendart.fss.or.kr/api"


def fetch_disclosures(api_key: str, corp_code: str, days: int = 30) -> list[dict]:
    end = dt.date.today()
    params = {"crtfc_key": api_key, "corp_code": corp_code, "bgn_de": (end - dt.timedelta(days=days)).strftime("%Y%m%d"),
              "end_de": end.strftime("%Y%m%d"), "page_count": 15}
    j = _get(f"{DART}/list.json", params).json()
    if j.get("status") not in ("000", "013"):  # 013 = 데이터 없음
        raise RuntimeError(f"DART list: {j.get('status')} {j.get('message')}")
    return [{"title": d["report_nm"].strip(), "date": d["rcept_dt"], "rcept_no": d["rcept_no"],
             "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={d['rcept_no']}"} for d in j.get("list", [])]


REPORT_NAMES = {"11013": "1분기", "11012": "반기", "11014": "3분기", "11011": "사업보고서"}


def _amount(s: str | None) -> float | None:
    if not s or s.strip() in ("", "-"):
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def fetch_financials(api_key: str, corp_code: str) -> dict | None:
    """가장 최근 정기보고서의 핵심 재무 (연결 기준) + 전년 동기 대비."""
    year = dt.date.today().year
    # 최신순: 올해 3Q, 반기, 1Q, 작년 사업보고서, 작년 3Q ...
    candidates = [(year, "11014"), (year, "11012"), (year, "11013"), (year - 1, "11011"),
                  (year - 1, "11014"), (year - 1, "11012"), (year - 1, "11013")]
    for y, code in candidates:
        j = _get(f"{DART}/fnlttSinglAcnt.json",
                 {"crtfc_key": api_key, "corp_code": corp_code, "bsns_year": str(y), "reprt_code": code}).json()
        if j.get("status") != "000":
            continue
        rows = [r for r in j["list"] if r.get("fs_div") == "CFS"] or j["list"]
        get = {}
        for r in rows:
            name = r["account_nm"].replace(" ", "")
            get.setdefault(name, r)

        def pick(*names):
            for n in names:
                if n in get:
                    return _amount(get[n].get("thstrm_amount")), _amount(get[n].get("frmtrm_amount"))
            return None, None

        rev, rev_prev = pick("매출액", "수익(매출액)", "영업수익")
        op, op_prev = pick("영업이익", "영업이익(손실)")
        ni, ni_prev = pick("당기순이익", "당기순이익(손실)")
        assets, _ = pick("자산총계")
        liab, _ = pick("부채총계")
        equity, _ = pick("자본총계")

        def yoy(a, b):
            return None if a is None or not b else round((a - b) / abs(b) * 100, 1)

        return {
            "period": f"{y}년 {REPORT_NAMES[code]}",
            "revenue": rev, "operating_income": op, "net_income": ni,
            "revenue_yoy": yoy(rev, rev_prev), "op_yoy": yoy(op, op_prev), "ni_yoy": yoy(ni, ni_prev),
            "op_margin": None if not rev or op is None else round(op / rev * 100, 1),
            "debt_ratio": None if not equity or liab is None else round(liab / equity * 100, 1),
            "assets": assets,
        }
    return None
