"""네트워크 없이 파이프라인을 시험하기 위한 '가짜' 시세 생성기 (실제 시세 아님)."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "fixtures")
out.mkdir(parents=True, exist_ok=True)
cfg = json.loads((ROOT / "config.json").read_text())
levels = {"005930.KS": 70000, "000660.KS": 180000, "GC=F": 2600, "SI=F": 30, "SPY": 600, "QQQ": 520, "^KS11": 2600,
          "^SOX": 5000, "NVDA": 140, "MU": 100, "TSM": 190, "^GSPC": 6000, "^IXIC": 19000, "^VIX": 16,
          "^TNX": 4.3, "DX-Y.NYB": 104, "KRW=X": 1400}
idx = pd.bdate_range(end="2026-12-16", periods=1260)
for i, t in enumerate(dict.fromkeys([a["ticker"] for a in cfg["assets"]] + [x["ticker"] for x in cfg["indicators"]])):
    rng = np.random.default_rng(i + 7)
    vol = 0.006 if t in ("KRW=X", "DX-Y.NYB") else 0.03 if t == "^VIX" else 0.018
    r = rng.normal(0.0003, vol, len(idx)) + 0.004 * np.sin(np.arange(len(idx)) / 40)
    c = levels[t] * np.exp(np.cumsum(r) - np.cumsum(r)[-1])
    h, l = c * (1 + abs(rng.normal(0, vol / 2, len(idx)))), c * (1 - abs(rng.normal(0, vol / 2, len(idx))))
    v = rng.lognormal(15, 0.4, len(idx))
    pd.DataFrame({"open": c, "high": h, "low": l, "close": c, "volume": v}, index=idx).to_csv(
        out / (t.replace("^", "_").replace("=", "_").replace(".", "_") + ".csv"))
print("fixtures ->", out)
