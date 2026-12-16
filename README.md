# 📈 주식 공부방

삼성전자 · SK하이닉스 · 금 · 은 · S&P500 · 나스닥을 추적하고, 단기/중장기 매수·매도 타이밍을 알려주는 **개인 공부용 모바일 웹앱**입니다.
서버 비용 없이 GitHub Actions(분석)와 GitHub Pages(화면), 텔레그램(알림)으로만 동작합니다.

```
GitHub Actions (장중 30분마다) → 시세·뉴스·공시 수집 → 지표·시그널·백테스트 → docs/data/latest.json
GitHub Pages → 휴대폰 홈 화면 앱
텔레그램 봇 → 시그널 변화 · 급등락 · 새 공시 · 아침 브리핑
```

## 설치 (15분)

### 1. GitHub Pages 켜기
저장소 → **Settings → Pages** → Source: `Deploy from a branch` → Branch: `main`, 폴더 `/docs` → Save
→ 1~2분 뒤 `https://<아이디>.github.io/<저장소이름>/` 주소가 생깁니다.

### 2. 텔레그램 봇 만들기
1. 텔레그램에서 **@BotFather** 검색 → `/newbot` → 이름 입력 → **토큰**을 받습니다 (`123456:ABC...` 형태)
2. 방금 만든 봇과 대화방을 열고 아무 메시지나 보냅니다 (예: `안녕`)
3. 브라우저에서 `https://api.telegram.org/bot<토큰>/getUpdates` 를 열면 `"chat":{"id":123456789` 가 보입니다 → 이 숫자가 **Chat ID**

### 3. DART API 키 (선택, 재무제표·공시용)
[opendart.fss.or.kr](https://opendart.fss.or.kr) → 회원가입 → **인증키 신청/관리** → 즉시 발급 (무료)

### 4. 비밀값 등록
저장소 → **Settings → Secrets and variables → Actions → New repository secret**

| 이름 | 값 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | 2-1의 토큰 |
| `TELEGRAM_CHAT_ID` | 2-3의 숫자 |
| `DART_API_KEY` | 3의 인증키 (선택) |

### 5. 첫 실행
저장소 → **Actions** 탭 → (처음이면 "I understand… enable" 클릭) → **시세 분석 업데이트** → **Run workflow** → `brief` 체크 → Run
→ 1~2분 뒤 텔레그램에 아침 브리핑이 오고, 앱에 데이터가 채워집니다.

### 6. 휴대폰 홈 화면에 추가
- **아이폰**: Safari로 앱 주소 열기 → 공유 버튼 → **홈 화면에 추가**
- **안드로이드**: Chrome으로 열기 → ⋮ 메뉴 → **홈 화면에 추가 / 앱 설치**

## 자동 실행 시간 (한국시간)
| 시간 | 내용 |
|---|---|
| 평일 08:20 | ☀️ 아침 브리핑 (간밤 미국·반도체·환율 + 내 자산 시그널) |
| 평일 09:00~15:30, 30분마다 | 한국장 업데이트, 시그널 변화 시 알림 |
| 23:00 / 02:00 / 05:00 | 미국장·금·은 업데이트 |

> GitHub 무료 스케줄은 몇 분~수십 분 늦게 실행될 수 있습니다.

## 종목 바꾸기
`config.json`의 `assets`에 추가하세요. 티커는 Yahoo Finance 기준입니다 (코스피 `.KS`, 코스닥 `.KQ`).
DART 기업코드(`dart_corp`)를 넣으면 재무·공시도 분석합니다.

## 시그널 구성
- **단기(2주)**: RSI, MACD 교차, 볼린저밴드, 20일선 추세, 거래량 급증, 5일 급등락, 간밤 SOX, 환율, VIX, 뉴스 감성
- **중장기(3개월)**: 200일선, 50/200 골든·데드크로스, 200일선 기울기·이격도, 12개월 모멘텀, 반도체 업황(SOX), 달러·금리(귀금속), 영업이익 증가율(DART)
- **가격 구간**: ATR(평균 변동폭) 기반 분할매수 1~3차, 목표가, 익절가, 손절가
- **백테스트**: 과거 5년간 같은 기술적 시그널 이후 10일/60일 수익률 적중률 vs 무작위 확률

## 로컬 테스트 (네트워크 없이)
```bash
pip install -r requirements.txt
python tests/make_fixtures.py /tmp/fx      # 가짜 시세 생성 (실제 데이터 아님)
python scripts/main.py --offline /tmp/fx --no-alert
cd docs && python -m http.server 8000      # http://localhost:8000
```

---
⚠️ 공부용 판단 보조 도구입니다. 시그널은 통계적 경향일 뿐 수익을 보장하지 않으며 투자 결정과 책임은 본인에게 있습니다.
