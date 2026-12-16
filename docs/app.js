"use strict";
const $view = document.getElementById("view");
const $tip = document.getElementById("tip");
let DATA = null;
let TAB = "home";
let RANGE = 130; // 차트 기본 6개월(거래일)

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = (v, d = 0) => (v == null || isNaN(v) ? "-" : Number(v).toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d }));
const money = (v, cur) => (cur === "KRW" ? nf(v) + "원" : cur === "PT" ? nf(v, 2) : "$" + nf(v, 2));
const sign = (v, d = 2) => (v == null ? "-" : (v > 0 ? "▲" : v < 0 ? "▼" : "") + nf(Math.abs(v), d) + "%");
const cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "flat");
const toneCls = (t) => (t === "buy" ? "buy" : t === "sell" ? "sell" : "");
const toneIcon = (t) => (t === "buy" ? "▲" : t === "sell" ? "▼" : "■");

// ------------------------------------------------------------- 내 포지션 (이 폰에만 저장)
const POS_KEY = "positions.v1";
const positions = () => JSON.parse(localStorage.getItem(POS_KEY) || "{}");
function savePosition(id, avg, qty) {
  const p = positions();
  if (avg > 0) p[id] = { avg, qty: qty || 0 }; else delete p[id];
  localStorage.setItem(POS_KEY, JSON.stringify(p));
}

// ------------------------------------------------------------- 데이터
async function load(force) {
  document.getElementById("updated").textContent = "불러오는 중…";
  try {
    const r = await fetch("data/latest.json" + (force ? "?t=" + Date.now() : ""), { cache: force ? "reload" : "default" });
    DATA = await r.json();
    const age = (Date.now() - new Date(DATA.updated).getTime()) / 60000;
    document.getElementById("updated").textContent = `업데이트 ${DATA.updated_kst} KST` + (age > 180 ? " · 오래된 데이터" : "");
  } catch (e) {
    document.getElementById("updated").textContent = "데이터를 불러오지 못했습니다";
  }
  render();
}

function render() {
  hideTip();
  if (!DATA) { $view.innerHTML = `<div class="empty">아직 데이터가 없습니다.<br>GitHub Actions가 처음 실행되면 채워집니다.</div>`; return; }
  const h = location.hash.slice(1);
  if (h.startsWith("a/")) return renderDetail(h.slice(2));
  if (TAB === "macro") return renderMacro();
  if (TAB === "study") return renderStudy();
  renderHome();
}

// ------------------------------------------------------------- 홈
function assetCard(a) {
  if (a.error) return `<div class="card"><div class="asset-name">${esc(a.name)}</div><div class="why">⚠️ ${esc(a.error)}</div></div>`;
  const pos = positions()[a.id];
  let posLine = "";
  if (pos) {
    const pl = (a.price / pos.avg - 1) * 100;
    posLine = `<div class="mypos">내 평단 ${money(pos.avg, a.currency)} · <b class="${cls(pl)}">${sign(pl, 1)}</b></div>`;
  }
  const badge = (hz, name) => `
    <div class="badge ${toneCls(a[hz].action.tone)}">
      <div class="h">${name}</div>
      <div class="v ${a[hz].action.tone === "buy" ? "up" : a[hz].action.tone === "sell" ? "down" : ""}">${toneIcon(a[hz].action.tone)} ${esc(a[hz].action.label)}</div>
      <div class="s">${a[hz].score > 0 ? "+" : ""}${nf(a[hz].score)}점</div>
    </div>`;
  const top = a.short.reasons[0] || a.long.reasons[0];
  return `<div class="card asset" data-id="${a.id}">
    <div class="asset-head">
      <div class="asset-name">${esc(a.name)}<small>${esc(a.ticker)}</small></div>
      <div class="price">${money(a.price, a.currency)}<div class="chg ${cls(a.change_pct)}">${sign(a.change_pct)}</div></div>
    </div>
    <div class="badges">${badge("short", "단기 (2주)")}${badge("long", "중장기 (3개월)")}</div>
    ${top ? `<div class="why">💡 ${esc(top.text)}</div>` : ""}
    ${posLine}
  </div>`;
}

function renderHome() {
  const r = DATA.regime;
  const hold = DATA.assets.filter((a) => a.holding), watch = DATA.assets.filter((a) => !a.holding);
  $view.innerHTML = `
    <div class="card regime"><b>${esc(r.label)}</b><p>${esc(r.text)}</p></div>
    <div class="section-title">💼 보유 자산</div>${hold.map(assetCard).join("")}
    <div class="section-title">👀 관심 지수</div>${watch.map(assetCard).join("")}
    <p class="note">시그널은 확률에 근거한 공부용 판단 보조입니다. 최종 결정은 직접 하세요.</p>`;
  $view.querySelectorAll(".asset").forEach((el) => el.addEventListener("click", () => { location.hash = "a/" + el.dataset.id; }));
}

// ------------------------------------------------------------- 상세
function meter(score, tone) {
  const left = 50 + score / 2;
  const color = tone === "buy" ? "var(--up)" : tone === "sell" ? "var(--down)" : "var(--hold)";
  return `<div class="meter" aria-hidden="true"><b style="left:${left}%;background:${color}"></b></div>`;
}

function reasonList(rs) {
  if (!rs.length) return `<p class="note">특별한 신호 없음 — 중립 구간</p>`;
  return `<ul class="reasons">${rs.map((r) => `<li><span class="pts ${cls(r.pts)}">${r.pts > 0 ? "+" : ""}${r.pts}</span><span>${esc(r.text)}</span></li>`).join("")}</ul>`;
}

function btBlock(bt, label) {
  const b = bt.buy, s = bt.sell;
  const cell = (st, name) => st.n ? `<div><b>${nf(st.hit, 0)}%</b><span>${name} 적중 (${st.n}회)</span></div>` : `<div><b>-</b><span>${name} 표본 없음</span></div>`;
  const edge = b.n && bt.base_up != null ? b.hit - bt.base_up : null;
  return `<div class="bt">${cell(b, "매수")}${cell(s, "매도")}<div><b>${nf(bt.base_up, 0)}%</b><span>아무 날 상승확률</span></div></div>
    <p class="note">과거 5년 ${label} 시그널 후 ${bt.horizon}거래일 결과 (기술적 항목만 재현).
    ${edge != null ? (edge > 3 ? `매수 시그널이 무작위보다 <b class="up">${nf(edge, 1)}%p</b> 더 잘 맞았습니다.` : edge < -3 ? `⚠️ 이 종목에서는 매수 시그널이 무작위보다 못했습니다 — 참고만 하세요.` : "무작위와 큰 차이 없음 — 다른 근거와 함께 보세요.") : ""}</p>`;
}

function renderDetail(id) {
  const a = DATA.assets.find((x) => x.id === id);
  if (!a || a.error) { location.hash = ""; return; }
  const L = a.levels, cur = a.currency, pos = positions()[a.id];
  let posHtml = "";
  if (pos) {
    const pl = (a.price / pos.avg - 1) * 100;
    const advice = positionAdvice(a, pos, pl);
    posHtml = `<table class="lv">
      <tr><td>평가손익률</td><td class="${cls(pl)}">${sign(pl, 2)}</td></tr>
      ${pos.qty ? `<tr><td>평가손익</td><td class="${cls(pl)}">${money((a.price - pos.avg) * pos.qty, cur)}</td></tr>` : ""}
    </table><div class="why">🧭 ${advice}</div>`;
  }
  $view.innerHTML = `
    <button class="back" onclick="location.hash=''">‹ 목록</button>
    <div class="detail-head">
      <div><h2>${esc(a.name)}</h2><div class="sub">${esc(a.ticker)} · ${a.date} 기준 · RSI ${nf(a.rsi, 0)}</div></div>
      <div class="big-price">${money(a.price, cur)}<div class="chg ${cls(a.change_pct)}">${sign(a.change_pct)}</div></div>
    </div>
    <div class="card">
      <div class="seg" id="rng">${[[65, "3개월"], [130, "6개월"], [260, "1년"]].map(([n, t]) => `<button data-n="${n}" class="${n === RANGE ? "on" : ""}">${t}</button>`).join("")}</div>
      <div class="chart-wrap" id="chart"></div>
      <div class="legend">
        <span><i style="background:var(--series-price)"></i>종가</span>
        <span><i style="background:var(--series-1)"></i>20일선</span>
        <span><i style="background:var(--series-2)"></i>60일선</span>
        <span><i style="background:var(--series-3)"></i>200일선</span>
        <span style="color:var(--up)"><i class="dash"></i>1차 매수</span>
        <span style="color:var(--down)"><i class="dash"></i>단기 목표</span>
      </div>
    </div>
    <div class="signal-big">
      ${["short", "long"].map((hz) => `<div class="badge ${toneCls(a[hz].action.tone)}">
        <div class="h">${hz === "short" ? "단기 (2주)" : "중장기 (3개월)"}</div>
        <div class="v ${a[hz].action.tone === "buy" ? "up" : a[hz].action.tone === "sell" ? "down" : ""}">${toneIcon(a[hz].action.tone)} ${esc(a[hz].action.label)}</div>
        <div class="s">${a[hz].score > 0 ? "+" : ""}${nf(a[hz].score)}점 / ±100</div>${meter(a[hz].score, a[hz].action.tone)}</div>`).join("")}
    </div>
    <div class="section-title">📍 매매 가격 구간</div>
    <div class="card"><table class="lv">
      <tr><td>1차 분할매수 <small>현재가 -0.5 ATR</small></td><td class="up">${money(L.buy_zones[0], cur)}</td></tr>
      <tr><td>2차 분할매수 <small>지지선</small></td><td class="up">${money(L.buy_zones[1], cur)}</td></tr>
      <tr><td>3차 분할매수 <small>강한 지지</small></td><td class="up">${money(L.buy_zones[2], cur)}</td></tr>
      <tr><td>단기 목표가 <small>+2 ATR</small></td><td>${money(L.short_target, cur)}</td></tr>
      <tr><td>익절 1차 / 2차</td><td class="down">${money(L.take_profit[0], cur)} / ${money(L.take_profit[1], cur)}</td></tr>
      <tr><td>단기 손절가 <small>-2 ATR</small></td><td>${money(L.short_stop, cur)}</td></tr>
      <tr><td>중장기 손절가 <small>200일선 -3%</small></td><td>${money(L.long_stop, cur)}</td></tr>
    </table><p class="note">ATR(하루 평균 변동폭) ${money(L.atr, cur)} = ${nf(L.atr_pct, 1)}%. 가격 구간은 변동성 기준 기계적 계산입니다.</p></div>

    <div class="section-title">🧑‍💼 내 포지션 (이 폰에만 저장)</div>
    <div class="card">
      <div class="form">
        <label>평단가<input id="avg" inputmode="decimal" placeholder="예: 65000" value="${pos ? pos.avg : ""}"></label>
        <label>수량<input id="qty" inputmode="decimal" placeholder="선택" value="${pos && pos.qty ? pos.qty : ""}"></label>
        <button class="save" id="savepos">저장</button>
      </div>
      <div style="margin-top:8px">${posHtml}</div>
    </div>

    <div class="section-title">⏱ 단기 근거</div><div class="card">${reasonList(a.short.reasons)}</div>
    <div class="section-title">🗓 중장기 근거</div><div class="card">${reasonList(a.long.reasons)}</div>
    <div class="section-title">🧪 이 시그널, 과거엔 맞았을까?</div>
    <div class="card">${btBlock(a.short.backtest, "단기")}</div>
    <div class="card">${btBlock(a.long.backtest, "중장기")}</div>
    ${a.financials ? finBlock(a.financials) : a.dart_corp && !DATA.has_dart ? `<div class="card warn-box">📄 재무제표·공시를 보려면 DART API 키를 GitHub Secrets에 등록하세요 (README 참고).</div>` : ""}
    ${a.disclosures && a.disclosures.length ? `<div class="section-title">📢 최근 공시</div><div class="card"><ul class="news">${a.disclosures.slice(0, 8).map((d) => `<li><a href="${esc(d.link)}" target="_blank" rel="noopener">${esc(d.title)}</a><div class="meta">${d.date}</div></li>`).join("")}</ul></div>` : ""}
    ${a.news && a.news.length ? `<div class="section-title">📰 최근 뉴스</div><div class="card"><ul class="news">${a.news.map(newsItem).join("")}</ul>
      <p class="note">헤드라인 키워드로 호재/악재를 자동 분류했습니다. 맥락은 직접 확인하세요.</p></div>` : ""}`;

  $view.querySelectorAll("#rng button").forEach((b) => b.addEventListener("click", () => { RANGE = +b.dataset.n; renderDetail(id); }));
  const onPos = () => { savePosition(a.id, parseFloat(document.getElementById("avg").value), parseFloat(document.getElementById("qty").value)); renderDetail(id); };
  document.getElementById("savepos").addEventListener("click", onPos);
  drawChart(document.getElementById("chart"), a);
  window.scrollTo(0, 0);
}

function positionAdvice(a, pos, pl) {
  const s = a.short.action.tone, l = a.long.action.tone, L = a.levels;
  if (a.price <= L.long_stop) return "중장기 손절가 이탈 — 보유 논리가 유효한지 점검하고 비중 축소를 검토하세요.";
  if (pl >= 20 && s === "sell") return `수익 ${nf(pl, 0)}% + 단기 과열 — 1/3 익절로 수익을 확정하고 나머지는 추세에 맡기는 구간.`;
  if (pl >= 10 && s === "sell") return "수익 구간에서 단기 매도 신호 — 일부 익절 후 1차 매수가 부근 재매수 전략.";
  if (pl < 0 && l === "buy" && s === "buy") return `평단 아래지만 단기·중장기 모두 매수 신호 — 분할 물타기 후보 구간 (1차 ${money(L.buy_zones[0], a.currency)}).`;
  if (pl < -10 && l === "sell") return "손실 구간 + 중장기 하락 추세 — 물타기 금지. 반등 시 비중 축소를 고려하세요.";
  if (l === "buy") return "중장기 추세 우호 — 보유 유지, 눌림목마다 분할 추가 매수.";
  if (l === "sell") return "중장기 추세 약화 — 신규 추가 매수는 보류, 반등 시 비중 조절.";
  return "뚜렷한 방향 없음 — 보유 유지하며 시그널 변화를 기다리세요.";
}

function finBlock(f) {
  const eok = (v) => (v == null ? "-" : nf(v / 1e8, 0) + "억");
  const y = (v) => (v == null ? "" : ` <small class="${cls(v)}">${sign(v, 0)}</small>`);
  return `<div class="section-title">📄 재무 요약 (${esc(f.period)}, 연결)</div><div class="card"><table class="lv">
    <tr><td>매출액</td><td>${eok(f.revenue)}${y(f.revenue_yoy)}</td></tr>
    <tr><td>영업이익</td><td>${eok(f.operating_income)}${y(f.op_yoy)}</td></tr>
    <tr><td>순이익</td><td>${eok(f.net_income)}${y(f.ni_yoy)}</td></tr>
    <tr><td>영업이익률</td><td>${nf(f.op_margin, 1)}%</td></tr>
    <tr><td>부채비율</td><td>${nf(f.debt_ratio, 1)}%</td></tr>
  </table><p class="note">괄호 안은 전년 동기 대비. 출처: 금융감독원 오픈DART</p></div>`;
}

function newsItem(n) {
  const t = n.sentiment > 0 ? `<span class="chip buy">▲ 호재</span>` : n.sentiment < 0 ? `<span class="chip sell">▼ 악재</span>` : `<span class="chip">중립</span>`;
  const when = n.published ? new Date(n.published).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  return `<li>${t}<a href="${esc(n.link)}" target="_blank" rel="noopener">${esc(n.title)}</a><div class="meta">${esc(n.source)} · ${when}</div></li>`;
}

// ------------------------------------------------------------- 차트 (SVG, 터치 크로스헤어)
function drawChart(el, a) {
  const C = a.chart, n = Math.min(RANGE, C.dates.length), s0 = C.dates.length - n;
  const sl = (arr) => arr.slice(s0);
  const series = [
    { key: "close", name: "종가", color: "var(--series-price)", w: 2 },
    { key: "sma20", name: "20일선", color: "var(--series-1)", w: 1.5 },
    { key: "sma60", name: "60일선", color: "var(--series-2)", w: 1.5 },
    { key: "sma200", name: "200일선", color: "var(--series-3)", w: 1.5 },
  ].map((s) => ({ ...s, v: sl(C[s.key]) }));
  const dates = sl(C.dates);
  const hl = [{ y: a.levels.buy_zones[0], c: "var(--up)" }, { y: a.levels.short_target, c: "var(--down)" }];
  const W = Math.max(280, Math.round(el.clientWidth || 340)), H = Math.round(W * 0.62), P = { l: 4, r: 52, t: 10, b: 22 };
  const vals = series.flatMap((s) => s.v).concat(hl.map((h) => h.y)).filter((v) => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
  const x = (i) => P.l + (i / (n - 1)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const path = (v) => v.map((p, i) => (p == null ? null : `${x(i).toFixed(1)},${y(p).toFixed(1)}`)).reduce((acc, pt, i, arr) => {
    if (pt == null) return acc; return acc + (i === 0 || arr[i - 1] == null ? "M" : "L") + pt; }, "");
  const ticks = [];
  for (let k = 0; k <= 4; k++) ticks.push(lo + ((hi - lo) * k) / 4);
  const fmtAx = (v) => (a.currency === "KRW" ? (v >= 10000 ? nf(v / 10000, 1) + "만" : nf(v)) : nf(v, v < 100 ? 1 : 0));
  const months = [];
  dates.forEach((d, i) => { if (i > 0 && d.slice(5, 7) !== dates[i - 1].slice(5, 7)) months.push(i); });
  const step = Math.ceil(months.length / 6) || 1;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(a.name)} 가격 차트">
    ${ticks.map((t) => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="#2a2a2a"/>
      <text x="${W - P.r + 6}" y="${y(t) + 4}" fill="var(--text-secondary)" font-size="11">${fmtAx(t)}</text>`).join("")}
    ${months.filter((_, k) => k % step === 0).map((i) => `<text x="${x(i)}" y="${H - 6}" fill="var(--text-secondary)" font-size="11" text-anchor="middle">${+dates[i].slice(5, 7)}월</text>`).join("")}
    ${hl.map((h) => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(h.y)}" y2="${y(h.y)}" stroke="${h.c}" stroke-dasharray="4 4" stroke-width="1.2" opacity=".8"/>`).join("")}
    ${series.slice().reverse().map((s) => `<path d="${path(s.v)}" fill="none" stroke="${s.color}" stroke-width="${s.w}" stroke-linejoin="round" stroke-linecap="round"/>`).join("")}
    <circle cx="${x(n - 1)}" cy="${y(series[0].v[n - 1])}" r="4" fill="var(--series-price)" stroke="var(--surface-1)" stroke-width="2"/>
    <line id="xh" y1="${P.t}" y2="${H - P.b}" stroke="#777" stroke-width="1" visibility="hidden"/>
    <circle id="xd" r="5" fill="var(--series-price)" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>
    <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hit"/>
  </svg>`;
  const svg = el.querySelector("svg"), xh = svg.querySelector("#xh"), xd = svg.querySelector("#xd");
  const move = (ev) => {
    const pt = ev.touches ? ev.touches[0] : ev;
    const r = svg.getBoundingClientRect();
    const sx = ((pt.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.round(((sx - P.l) / (W - P.l - P.r)) * (n - 1))));
    xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
    xd.setAttribute("cx", x(i)); xd.setAttribute("cy", y(series[0].v[i])); xd.setAttribute("visibility", "visible");
    $tip.innerHTML = `<div><b>${dates[i]}</b></div>` + series.filter((s) => s.v[i] != null)
      .map((s) => `<div class="row"><span><i style="background:${s.color}"></i>${s.name}</span><b>${money(s.v[i], a.currency)}</b></div>`).join("");
    $tip.hidden = false;
    const tx = Math.min(window.innerWidth - $tip.offsetWidth - 8, Math.max(8, pt.clientX - $tip.offsetWidth / 2));
    $tip.style.left = tx + "px"; $tip.style.top = r.top - $tip.offsetHeight - 8 + "px";
    if (r.top - $tip.offsetHeight - 8 < 60) $tip.style.top = r.bottom + 8 + "px";
  };
  const end = () => { xh.setAttribute("visibility", "hidden"); xd.setAttribute("visibility", "hidden"); hideTip(); };
  const hit = svg.querySelector("#hit");
  hit.addEventListener("mousemove", move); hit.addEventListener("mouseleave", end);
  hit.addEventListener("touchstart", move, { passive: true }); hit.addEventListener("touchmove", move, { passive: true });
  hit.addEventListener("touchend", end);
}
function hideTip() { $tip.hidden = true; }

function spark(vals, up) {
  if (!vals || vals.length < 2) return "";
  const lo = Math.min(...vals), hi = Math.max(...vals), W = 120, H = 34;
  const d = vals.map((v, i) => `${i ? "L" : "M"}${((i / (vals.length - 1)) * W).toFixed(1)},${(2 + (1 - (v - lo) / (hi - lo || 1)) * (H - 4)).toFixed(1)}`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path d="${d}" fill="none" stroke="${up ? "var(--up)" : "var(--down)"}" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>`;
}

// ------------------------------------------------------------- 시장 지표
function renderMacro() {
  const m = DATA.metals || {};
  let metal = "";
  if (m.gold_krw_g) {
    const g = m.gold_1m, r = m.gold_silver_ratio;
    metal = `<div class="section-title">🥇 귀금속</div><div class="card"><table class="lv">
      <tr><td>금 1g 원화 환산 <small>국제가×환율</small></td><td>${nf(m.gold_krw_g)}원</td></tr>
      ${g ? `<tr><td>최근 1개월 원화 금 수익률</td><td class="${cls(g.krw)}">${sign(g.krw, 1)}</td></tr>
      <tr><td>&nbsp;└ 달러 금값 변동</td><td class="${cls(g.usd)}">${sign(g.usd, 1)}</td></tr>
      <tr><td>&nbsp;└ 환율 효과</td><td class="${cls(g.fx)}">${sign(g.fx, 1)}</td></tr>` : ""}
      ${r ? `<tr><td>금/은 비율 <small>5년 중 상위 ${nf(100 - r.percentile_5y, 0)}%</small></td><td>${nf(r.value, 1)}</td></tr>` : ""}
    </table><p class="note">금/은 비율이 높을수록(80↑) 금 대비 은이 싸다는 뜻. 원화로 금을 보유하면 환율이 수익률의 큰 부분을 차지합니다.</p></div>`;
  }
  $view.innerHTML = `${metal}<div class="section-title">🌍 선행·거시 지표</div>
    <div class="grid2">${DATA.macro.map((x) => `<div class="mcard">
      <div class="n">${esc(x.name)}</div>
      <div class="p">${nf(x.price, x.price < 100 ? 2 : 0)} <span class="chg ${cls(x.change_pct)}">${sign(x.change_pct)}</span></div>
      ${spark(x.spark, x.spark[x.spark.length - 1] >= x.spark[0])}
      <div class="d">20일 ${sign(x.change_20d, 1)} · ${x.above_sma200 == null ? "" : x.above_sma200 ? "200일선 위" : "200일선 아래"}</div>
      <div class="d">${esc(x.note)}</div></div>`).join("")}</div>
    <p class="note">작은 그래프는 최근 60거래일 흐름.</p>`;
}

// ------------------------------------------------------------- 공부 노트
function renderStudy() {
  $view.innerHTML = `<div class="study">
  <div class="card"><h3>🎯 점수는 이렇게 매깁니다</h3>
    <p>각 근거가 +/− 점수를 주고 합산합니다 (−100 ~ +100).</p>
    <ul><li><b>+40 이상</b> 적극 매수 · <b>+15 이상</b> 매수</li><li><b>−15 이하</b> 일부 익절/매수 보류 · <b>−40 이하</b> 비중 축소</li><li>그 사이는 관망/보유 유지</li></ul>
    <p>단기와 중장기가 <b>엇갈릴 때</b>가 가장 중요합니다. 예) 중장기 매수 + 단기 매도 = "좋은 종목이 잠시 과열" → 눌림목을 기다리는 자리.</p></div>
  <div class="card"><h3>📈 RSI (상대강도지수)</h3><p>최근 14일 상승폭과 하락폭의 비율. 70 이상은 과열, 30 이하는 과매도. 강한 상승장에서는 70 이상이 오래 유지되기도 하니 추세와 함께 보세요.</p></div>
  <div class="card"><h3>〰️ MACD</h3><p>단기(12일)와 장기(26일) 지수이동평균의 차이. 시그널선을 위로 뚫으면 골든크로스(상승 전환), 아래로 뚫으면 데드크로스.</p></div>
  <div class="card"><h3>📏 볼린저밴드</h3><p>20일선 ± 2표준편차. 가격의 약 95%가 밴드 안에 머뭅니다. 하단 이탈은 과매도, 상단 돌파는 과열 — 단, 추세가 강하면 밴드를 타고 계속 갑니다.</p></div>
  <div class="card"><h3>📐 이동평균선과 골든크로스</h3><p>200일선은 '장기 추세의 생명선'. 50일선이 200일선을 뚫고 올라가면 골든크로스, 내려가면 데드크로스. 기관이 가장 많이 보는 선입니다.</p></div>
  <div class="card"><h3>📊 ATR (평균 진폭)</h3><p>하루 평균 움직임. 매수 구간·목표가·손절가를 이 폭으로 계산해서, 변동성이 큰 종목일수록 구간을 넓게 잡습니다.</p></div>
  <div class="card"><h3>🔗 반도체 투자자가 꼭 볼 것</h3><ul>
    <li><b>필라델피아 반도체지수(SOX)</b>: 간밤 미국 반도체 흐름 → 오늘 아침 삼성전자·하이닉스 시초가</li>
    <li><b>마이크론 실적</b>: 메모리 업황을 한국보다 먼저 발표</li>
    <li><b>원/달러 환율</b>: 환율 급등 = 외국인 매도 압력</li>
    <li><b>외국인 순매수</b>: 한국 반도체 주가의 실질적 결정권자</li></ul></div>
  <div class="card"><h3>🥇 금·은 투자자가 꼭 볼 것</h3><ul>
    <li><b>달러인덱스</b>: 달러와 금은 대체로 반대로 움직입니다</li>
    <li><b>미국 실질금리</b>: 금리가 오르면 이자 없는 금의 매력이 떨어짐</li>
    <li><b>금/은 비율</b>: 80 이상이면 은이 상대적으로 저평가</li>
    <li><b>환율</b>: 원화 기준 수익률 = 금값 변동 + 환율 변동</li></ul></div>
  <div class="card"><h3>🧪 백테스트를 믿어야 할까?</h3><p>"매수 시그널 적중률"이 "아무 날 상승확률"보다 높아야 의미가 있습니다. 표본(회수)이 20회 미만이면 우연일 수 있어요. 과거에 맞았다고 미래에도 맞는 건 아닙니다.</p></div>
  <div class="card warn-box">⚠️ 이 앱은 공부용 판단 보조 도구입니다. 시그널은 통계적 경향일 뿐 수익을 보장하지 않으며, 투자 결정과 책임은 본인에게 있습니다.</div>
  </div>`;
}

// ------------------------------------------------------------- 이벤트
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  TAB = b.dataset.tab;
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
  if (location.hash) location.hash = ""; else render();
  window.scrollTo(0, 0);
}));
document.getElementById("refresh").addEventListener("click", () => load(true));
window.addEventListener("hashchange", render);
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(true); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
load(false);
