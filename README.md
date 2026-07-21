# 혼디길 MVP

제주에서 가볍게 걷고 쉬며, 완주 기록과 주변 로컬 맛집을 만나는 모바일 우선 웹페이지입니다. `index.html`은 `static/assets/`의 CSS와 JavaScript ES 모듈을 불러오며, 별도 패키지 설치나 빌드 없이 브라우저 `localStorage`를 사용하는 정적 화면으로 동작합니다. Django 백엔드에서 실행하면 같은 진입 화면과 정적 파일 구조를 그대로 사용합니다.

백엔드 설치와 실행은 [BACKEND.md](BACKEND.md)를 먼저 확인해 주세요. 권장 실행 주소는 `http://127.0.0.1:8000/`이며, Django는 기존 `index.html`을 시작 화면으로 그대로 제공합니다.

네트워크 또는 백엔드 연결이 끊겨도 화면의 로컬 상태를 유지해 기본 흐름을 계속 사용할 수 있습니다. 이용자가 선택 동의한 경우에만 화면·코스·맛집 이용 이벤트를 암호화된 Django API로 보내며, 실패한 이벤트는 최대 200개·7일 범위에서 재전송합니다. 별명과 GPS 좌표는 분석 이벤트에 포함하지 않습니다. Google Sheets 수집기는 폐기되었고 `Code.gs`는 모든 요청을 `ok=false`, `status=410` JSON으로 거부합니다. Apps Script 제약상 실제 HTTP 상태는 200일 수 있으므로 기존 웹 앱 배포 자체를 중지해야 합니다.

## 파일 구성

| 파일 | 역할 |
| --- | --- |
| `index.html` | 공통 문서 구조와 정적 자원 경로만 담은 GitHub Pages 진입점 |
| `static/assets/css/styles.css` | 반응형 레이아웃과 전체 UI 스타일 |
| `static/assets/js/app.js` | 화면 렌더링, 상태, 지도, GPS와 사용자 이벤트 진입점 |
| `static/assets/js/core/geo.js` | 경로 디코딩, 거리 계산과 경로 길이 보정 유틸리티 |
| `static/assets/js/data/navigation.js` | 공통 내비게이션 항목 |
| `static/assets/js/data/courses.js` | 코스 메타데이터와 기본 좌표 |
| `static/assets/js/data/route-shapes.js` | OpenStreetMap 보행 경로 인코딩 데이터 |
| `static/assets/js/data/restaurants.js` | 코스 주변 식당과 실제 지도 좌표 데이터 |
| `static/assets/js/data/legal.js` | 이용약관, 개인정보와 위치정보 안내 문구 |
| `static/assets/` | 혼디길 전용 제주 이미지와 정적 프런트엔드 자원 |
| `Code.gs` | 비활성화된 레거시 Apps Script 수집기(신규 배포 금지) |
| `README.md` | 실행, 배포, Sheets 연동, 제한 및 테스트 안내 |
| `manage.py`, `config/`, `api/` | Django 설정, 데이터 모델, REST API, 관리자 및 자동 테스트 |
| `requirements.txt` | Python 3.14.6·Django 6.0.7 기준 고정 백엔드 의존성 |
| `.env.example` | 로컬·운영 환경 변수 예시 |
| `BACKEND.md` | 가상환경, DB, API, CSRF, 배포 준비 상세 안내 |

## 로컬에서 실행하기

### 빠른 확인

프런트엔드는 브라우저 표준 ES 모듈을 사용하므로 `index.html`을 `file://`로 더블 클릭하지 말고 아래 로컬 정적 서버 또는 Django 개발 서버로 실행합니다. npm 설치나 번들링은 필요하지 않습니다. GPS 권한도 브라우저 정책상 `localhost` 또는 HTTPS에서 확인해야 합니다.

### 권장 실행 방법

백엔드까지 포함한 권장 실행 방법입니다.

```powershell
.\.venv\Scripts\Activate.ps1
python manage.py migrate
python manage.py seed_web_catalog
python manage.py runserver
```

브라우저에서 `http://127.0.0.1:8000/`을 여세요. 정적 화면만 확인하려면 Windows PowerShell에서 다음 중 하나를 실행할 수도 있습니다.

```powershell
py -m http.server 8080
```

또는 Node.js가 설치되어 있다면 다음을 사용할 수 있습니다.

```powershell
npx serve . -l 8080
```

그다음 브라우저에서 `http://localhost:8080`을 엽니다. 이 정적 미리보기에는 별도 빌드가 필요하지 않지만 Django API를 함께 확인하려면 위의 권장 실행 방법을 사용합니다.

> Leaflet 지도와 OpenStreetMap 지도 타일, Pretendard 웹폰트는 인터넷 연결이 있어야 표시됩니다. 외부 리소스가 실패해도 나머지 로컬 기능은 사용할 수 있어야 합니다.

## 정적 호스팅 배포

GitHub Pages와 Cloudflare Pages의 정적 배포만으로는 Python/Django가 실행되지 않습니다. 정적 배포본은 `localStorage` 기반 오프라인 우선 화면으로 동작하며 Django 세션, 서버 검증, 서버 완주 기록과 `/admin/`은 제공하지 않습니다. Django 기능까지 공개하려면 백엔드를 별도 Python 호스팅에 배포하고, HTTPS API 주소와 CORS·CSRF 허용 출처를 함께 설정해야 합니다.

### GitHub Pages

1. `index.html`, `.nojekyll`, `static/` 디렉터리를 포함한 저장소 파일을 브랜치에 올립니다.
2. GitHub 저장소의 **Settings → Pages**로 이동합니다.
3. 배포 소스를 **Deploy from a branch**로 선택합니다.
4. 사용할 브랜치와 `/ (root)` 폴더를 선택해 저장합니다.
5. 표시된 `https://<계정>.github.io/<저장소>/` 주소에서 확인합니다.

`Code.gs`와 Django 백엔드는 GitHub Pages에서 실행되지 않습니다. 분석 기능에는 Django API가 필요하며 레거시 Apps Script는 새로 배포하지 않습니다.

### Cloudflare Pages

Git 저장소를 연결하는 경우 다음처럼 설정합니다.

- Framework preset: `None`
- Build command: 비움
- Build output directory: `.`
- Root directory: 저장소 최상위

또는 Cloudflare Pages의 정적 파일 직접 업로드 기능으로 저장소 루트의 공개 파일 전체를 올립니다. `index.html`, `_headers`, `.nojekyll`, `static/`이 함께 배포되어야 하며 `.env`, `.git`, `.wrangler`, Django 소스와 로컬 DB는 업로드하지 않습니다. 배포 뒤 발급된 HTTPS 주소에서 GPS 권한, 보안 헤더, 외부 링크와 모바일 하단 메뉴를 다시 확인합니다.

운영 구성은 **Cloudflare Pages(정적 프런트엔드) + Render Django API/Gunicorn + PostgreSQL**입니다. `render.yaml`에는 웹 서비스와 매일 03:17 KST에 180일 초과 분석 데이터를 지우는 cron이 정의되어 있습니다. Render cron은 무료 플랜이 없어 생성 전에 비용을 확인해야 합니다. 실제 도메인·DB·비밀값은 저장소에 넣지 않고 호스팅 환경 변수로 주입합니다. 분석 동의 저장소가 출처별로 갈라지지 않도록 공개 프런트엔드는 `https://hondigil.com` 하나만 API CORS·CSRF에 허용하고 `www`는 Cloudflare에서 canonical 주소로 리디렉션합니다.

## KPI 수집과 관리자 대시보드

브라우저는 설정에서 명시적으로 동의한 경우에만 `/api/v1/analytics/session/`으로 별명과 분리된 익명 분석 프로필을 만듭니다. 이벤트는 허용 목록, 동의 epoch, CSRF, 세션 소유권, 64KB 요청 제한, 배치당 20개 제한, IP·프로필 속도 제한과 `requestId` 중복 방지를 통과해야 저장됩니다. 오프라인 대기열은 최대 200개·7일이며 여러 탭의 전송은 짧은 소유권 lease로 조정합니다.

| KPI | 집계식 |
| --- | --- |
| 코스 상세 조회율 | 코스 상세 조회 고유 사용자 ÷ 서버 방문 고유 사용자 |
| 코스 시작률 | 실제 GPS 흐름 시작 고유 사용자 ÷ 코스 상세 조회 고유 사용자 |
| 코스 완주율 | 같은 익명 여정의 실제 GPS 흐름 완료 고유 사용자 ÷ 시작 고유 사용자 |
| 위치 인증 성공률 | Django가 판정한 출발·도착 인증 성공 시도 ÷ 전체 서버 인증 시도 |
| 브라우저 GPS 획득률 | 최초 좌표 획득 성공 이벤트 ÷ GPS 결과 이벤트(좌표 미수집, 참고 지표) |
| 맛집 클릭률 | 맛집 클릭 고유 사용자 ÷ 화면에 50% 이상 노출된 고유 사용자 |
| 길찾기 클릭률 | 길찾기 클릭 고유 사용자 ÷ 맛집 클릭 고유 사용자 |
| 나의 제주방 방문률 | 제주방 방문 고유 사용자 ÷ 서버 방문 고유 사용자 |
| 재방문율 | 한국 시간 기준 서로 다른 날에 2일 이상 방문한 사용자 ÷ 방문 사용자 |
| 사용자별 평균 코스 이용 횟수 | 실제 GPS 흐름 시작 건수 ÷ 서버 방문 고유 사용자 |
| 코스 진행 중 중단률 | 시작 후 24시간이 지났고 같은 여정 완료가 없는 여정 ÷ 24시간이 지난 시작 여정 |
| 관리자 데이터 수집 성공률 | 브라우저가 확인한 ACK 수 ÷ ACK+영구 거부+로컬 폐기(아직 대기 중인 건 제외) |

대시보드는 `/admin/analytics/`에서 확인합니다. `is_staff`와 전용 `api.view_analytics_dashboard` 권한이 모두 필요하고, 원본 이벤트 화면은 superuser만 볼 수 있습니다. 날짜·코스 필터, KPI 카드, 이용 퍼널, 일별 추이, 코스별 표와 데이터 품질 진단을 제공하며 서버 수신 시각만 사용합니다. 어떤 조각이든 서로 다른 분석 프로필이 5명 미만이면 정확한 값·분수·그래프를 숨깁니다.

GPS 좌표는 인증 거리 계산 직후 폐기하며 이벤트나 인증 시도 DB 행에 저장하지 않습니다. 현재 동의 epoch 이후 데이터만 집계하고 원본은 최대 180일 보관합니다. `render.yaml`의 일일 cron 또는 `python manage.py purge_analytics`로 만료 데이터를 삭제하고 DB 백업도 같은 상한에 맞춰야 합니다.

## 폐기된 Google Sheets 이벤트 수집 구조

> 아래 내용은 기존 배포 정리를 위한 기록입니다. `Code.gs`는 `LEGACY_EVENT_INGEST_ENABLED=false`로 고정되어 있으며 신규 KPI 수집에 사용하지 않습니다. 기존 Apps Script 배포를 중지하고 수집 토큰을 폐기한 뒤, Sheets의 위치·닉네임·User-Agent·URL 열을 삭제하세요.

연동 시 모든 이벤트는 `Events`라는 한 시트에 한 행씩 추가됩니다. `setupSheets()`가 시트와 헤더를 자동으로 준비합니다.

| 순서 | 열 이름 | 내용 |
| ---: | --- | --- |
| 1 | `received_at` | Apps Script가 받은 시각 |
| 2 | `occurred_at` | 브라우저에서 이벤트가 발생한 시각 |
| 3 | `request_id` | 재전송 중복 방지용 요청 ID |
| 4 | `event_type` | 허용된 이벤트 이름 |
| 5 | `anonymous_id` | 브라우저에 저장된 무작위 익명 ID |
| 6 | `nickname` | 사용자가 정한 닉네임 |
| 7 | `course_id` | 코스 ID |
| 8 | `course_name` | 코스 이름 |
| 9 | `restaurant_id` | 맛집 ID |
| 10 | `restaurant_name` | 맛집 이름 |
| 11 | `result` | `success`, `failure`, `cancelled`, `pending` 중 하나 |
| 12 | `latitude` | 사용자가 동의해 보낸 위도 |
| 13 | `longitude` | 사용자가 동의해 보낸 경도 |
| 14 | `accuracy_m` | 브라우저가 보고한 GPS 정확도(미터) |
| 15 | `target` | 클릭 또는 인증 대상 |
| 16 | `destination_url` | 외부 길찾기 URL |
| 17 | `page` | 이벤트가 발생한 화면 |
| 18 | `user_agent` | 브라우저 정보(클라이언트가 보낸 경우만) |
| 19 | `schema_version` | 현재 스키마 버전 `1` |
| 20 | `data_json` | 크기가 제한된 추가 JSON 데이터 |

시트 이름과 첫 행의 열 순서는 바꾸지 않는 것을 권장합니다. 코드가 예상과 다른 헤더를 발견하면 기존 데이터를 임의로 덮어쓰지 않고 `INVALID_SHEET_HEADER` 오류를 반환합니다.

### 허용 이벤트

| 이벤트 | 발생 시점 | 추가 필수값 |
| --- | --- | --- |
| `user_registered` | 사용자 최초 닉네임 등록 | `nickname` |
| `user_visited` | 사용자 접속 | 없음 |
| `course_viewed` | 코스 상세 조회 | `courseId` |
| `course_started` | 코스 시작 | `courseId` |
| `start_verified` | 출발 위치 인증 | `courseId` |
| `finish_verified` | 도착 위치 인증 | `courseId` |
| `photo_verified` | 사진 선택 인증 | `courseId` |
| `course_completed` | 완주 저장 | `courseId` |
| `restaurant_clicked` | 맛집 카드 클릭 | `restaurantId` |
| `directions_clicked` | 길찾기 링크 클릭 | `restaurantId` |

사진 원본 또는 Base64 문자열은 Sheets로 전송하지 않습니다. 사진은 MVP에서 현재 브라우저의 미리보기와 인증 여부 확인에만 사용합니다.

## [폐기됨] Apps Script 설치 및 배포 기록 — 실행 금지

> 아래 절은 기존 배포를 찾아 제거하기 위한 과거 기록입니다. 새 웹 앱을 만들거나 `LEGACY_EVENT_INGEST_ENABLED`를 변경하지 마세요. 신규 통계는 Django API만 사용합니다.

### 1. 스프레드시트와 스크립트 만들기

1. 새 Google 스프레드시트를 만듭니다.
2. **확장 프로그램 → Apps Script**를 엽니다.
3. 기본 `Code.gs` 내용을 지우고 이 폴더의 `Code.gs` 전체를 붙여 넣어 저장합니다.
4. 함수 목록에서 `setupSheets`를 선택해 한 번 실행합니다.
5. 첫 실행 권한 요청을 승인합니다.
6. 스프레드시트에 `Events` 시트와 21개 열이 생겼는지 확인합니다.

`setupSheets()`는 웹 앱 실행 때 대상 시트를 안정적으로 찾도록 현재 스프레드시트 ID를 Script Properties의 `SPREADSHEET_ID`에 저장합니다. 스프레드시트에 바인딩하지 않은 독립 Apps Script 프로젝트라면 실행 전에 **프로젝트 설정 → 스크립트 속성**에 `SPREADSHEET_ID`를 직접 추가합니다. 값은 스프레드시트 URL의 `/d/`와 `/edit` 사이 문자열입니다.

이 절은 기존 배포의 구조를 식별해 정리하기 위한 기록일 뿐입니다. `LEGACY_EVENT_INGEST_ENABLED`를 변경하거나 토큰을 다시 설정하지 마세요. 기존 배포에서는 `clearEventIngestToken`으로 토큰을 제거한 뒤 웹 앱 배포와 연결된 스프레드시트를 폐기합니다.

### 2. 웹 앱 배포

1. Apps Script 우측 상단의 **배포 → 새 배포**를 누릅니다.
2. 유형으로 **웹 앱**을 선택합니다.
3. 실행 사용자는 **나**로 설정합니다.
4. 접근 권한은 호출할 서버가 접근 가능한 최소 범위로 설정합니다. **모든 사용자**로 공개하더라도 유효한 수집 토큰과 익명 ID 서명이 없으면 이벤트는 거부됩니다.
5. 배포하고 권한을 승인합니다.
6. 발급된 `/exec`로 끝나는 웹 앱 URL을 복사합니다. `/dev` URL은 편집 권한이 있는 개발 테스트용이므로 정적 배포에 사용하지 않습니다.

코드를 수정한 뒤에는 **배포 → 배포 관리 → 수정 → 새 버전**으로 다시 배포해야 운영 `/exec` 주소에 반영됩니다.

### 3. 신뢰 가능한 서버에서 호출

Apps Script 수집 토큰은 브라우저에서 숨길 수 없으므로 정적 프런트엔드가 `/exec` 주소를 직접 호출하지 않습니다. 브라우저는 같은 출처의 Django API처럼 CSRF와 세션 소유권을 검증하는 서버만 호출하고, Sheets 복제가 필요하면 그 서버가 Apps Script를 서버 간 요청으로 호출합니다.

### 4. 서버 간 전송 형식

아래 코드는 서버 런타임에서만 실행해야 합니다. 최초 이벤트에는 `anonymousId`를 생략할 수 있으며, 응답으로 받은 `anonymousId`와 `anonymousToken`은 서버가 사용자 세션에 연결해 보관합니다. 이후 요청에서는 두 값을 함께 보내야 합니다.

```javascript
const response = await fetch(process.env.HONDIGIL_APPS_SCRIPT_URL, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json; charset=utf-8' },
  body: JSON.stringify({
    ingestToken: process.env.HONDIGIL_APPS_SCRIPT_INGEST_TOKEN,
    schemaVersion: 1,
    requestId: 'req_서버에서_생성한_UUID',
    eventType: 'course_viewed',
    nickname: '혼디러',
    occurredAt: new Date().toISOString(),
    data: { courseId: 'course-aewol', page: 'course-detail' }
  })
});
const result = await response.json();
```

재전송 요청에는 다음 필드를 추가합니다.

```javascript
{
  ingestToken: process.env.HONDIGIL_APPS_SCRIPT_INGEST_TOKEN,
  anonymousId: storedAnonymousId,
  anonymousToken: storedAnonymousToken
}
```

문제가 생기면 다음을 확인합니다.

- URL이 `/exec`로 끝나는 최신 배포 URL인지
- `setEventIngestToken` 실행 뒤 수집이 활성화되었는지
- 서버 비밀 저장소의 수집 토큰이 설정 때 사용한 값과 같은지
- 기존 익명 ID에 대응하는 `anonymousToken`을 함께 보냈는지

`mode: 'no-cors'`나 정적 코드에 수집 토큰을 넣는 방식은 보안 해결책으로 간주하지 않습니다.

### 5. 중복과 재전송

- 각 전송은 브라우저에서 만든 고유 `requestId`를 포함합니다.
- 실패한 요청을 재시도할 때는 **새 ID를 만들지 말고 같은 `requestId`**를 사용합니다.
- Apps Script는 `ScriptLock`을 잡은 상태에서 `request_id`, 익명 ID, 정규화된 payload 해시를 모두 비교한 뒤 같은 요청만 중복으로 처리합니다.
- URL이 없거나 네트워크가 실패해도 사용자 화면 흐름을 막지 않아야 합니다. 프런트엔드 대기열에 보관한 뒤 다음 접속 또는 온라인 복귀 때 다시 시도합니다.
- Apps Script 또는 Sheets 할당량을 넘는 대규모 트래픽용 구조는 아닙니다.

## [폐기됨] Apps Script 관리자 비밀번호 데모 기록 — 실행 금지

`Code.gs`는 비밀번호 평문을 코드나 시트에 저장하지 않고 Script Properties의 salt + SHA-256 해시로 확인하는 데모 구조를 제공합니다.

1. Apps Script **프로젝트 설정 → 스크립트 속성**을 엽니다.
2. `ADMIN_PASSWORD_SETUP_VALUE`에 10자 이상의 임시 설정값을 넣습니다.
3. 편집기에서 `setAdminPassword`를 한 번 실행합니다.
4. 함수가 평문 속성을 삭제하고 `ADMIN_PASSWORD_SALT`, `ADMIN_PASSWORD_HASH`, `ADMIN_LOGIN_ENABLED=true`를 설정했는지 확인합니다.

관리자 확인 요청은 다음처럼 보낼 수 있습니다.

```json
{
  "action": "admin-login",
  "password": "사용자가 입력한 값"
}
```

중요한 제한이 있습니다.

- 이 엔드포인트는 비밀번호 일치 여부만 확인하며 서버 세션이나 권한 토큰을 발급하지 않습니다.
- 프런트엔드의 관리자 화면 잠금과 `sessionStorage`는 데모 UI일 뿐 보안 경계가 아닙니다.
- 초기 테스트 암호 `0000` 같은 값이나 HTML에 들어 있는 비교 코드는 운영 전에 반드시 제거해야 합니다.
- 관리자 기능을 끄고 해시를 지우려면 Apps Script 편집기에서 `clearAdminPassword`를 실행합니다.

## 구현된 MVP 범위

- 최초 접속 시 닉네임 등록, 무작위 익명 ID 생성과 로컬 저장, Django 연결 시 세션 기반 익명 프로필 동기화
- 닉네임 변경·삭제·재등록, 기록과 브라우저 저장 데이터 초기화, 연결된 Django 사용자 데이터 반영
- 모바일 우선 홈, 추천 코스, 최근 완주 요약, 아이콘과 텍스트를 함께 쓴 하단 메뉴
- 걷기/러닝, 거리, 난이도 필터가 있는 제주 샘플 코스 목록과 Django 코스·맛집 조회
- 코스 상세 정보, 준비물·주의사항, Leaflet/OpenStreetMap 경로 지도
- 코스 시작·중단과 진행 상태의 `localStorage` 복구, Django 연결 시 서버 활동 동기화
- Geolocation API 기반 출발·도착 거리 인증, 권한 거부·오류 안내, 연결 시 서버 거리 재검증, 기본 비활성화된 개발용 인증 우회
- 모바일 카메라/파일 선택, 사진 미리보기, 삭제 및 다시 선택
- 사진 원본을 전송하지 않는 메타데이터 인증과 출발·도착·사진 조건 확인 뒤 완주 기록 저장·서버 동기화
- 완주 코스 주변 로컬 맛집 샘플, 네이버·카카오 길찾기 외부 링크와 클릭 기록
- 닉네임과 익명 ID 일부, 누적 거리, 최근 기록을 보여 주는 ‘나의 제주방’
- 최근 이벤트와 별도 누적 집계를 이용한 로컬 관리자 데모, Django 연결 시 서버 데이터용 `/admin/`
- Django 이벤트 수집과 선택형 Apps Script 이벤트 전송, 실패 대기열·재시도, `requestId` 중복 방지 계약
- 반응형 레이아웃, 키보드 포커스, 모션 감소 환경 대응, iPhone safe area 여백

## 아직 구현하지 않은 기능과 한계

- 회원 계정, 소셜 로그인, 기기 간 기록 동기화는 없습니다.
- 코스·맛집 데이터는 `static/assets/js/data/`와 `seed_web_catalog`로 동기화되는 MVP 샘플이며 실시간 영업 정보가 아닙니다.
- 지도는 외부 타일 네트워크가 필요하고 오프라인 지도는 제공하지 않습니다.
- GPS는 브라우저와 기기에서 보고한 위치를 사용합니다. 실내, 절전 모드, 권한 설정에 따라 오차가 크며 부정 사용을 막는 강한 증명이 아닙니다.
- 이동 경로를 계속 추적하거나 실제 이동 거리·칼로리를 계산하지 않습니다.
- 사진은 서버에 업로드하거나 영구 저장하지 않고, 음식 인식도 하지 않습니다.
- 네이버·카카오 길찾기는 외부 웹페이지 연결이며 앱 설치 여부나 경로 결과를 보장하지 않습니다.
- 할인, 예약, 결제, 쿠폰 기능은 없습니다.
- 로컬 관리자 데모 통계는 해당 브라우저 이벤트만 집계합니다. Django `/admin/`은 서버에 저장된 모델을 관리하지만 별도의 운영 분석 대시보드는 아닙니다.
- Apps Script 관리자 확인은 데모이며 역할 관리, 서버 세션, 로그인 시도 제한, 계정 잠금, 비밀번호 재설정 흐름이 없습니다.
- Google Sheets/Apps Script는 소규모 MVP 확인용이며, 동시 접속·이벤트 양이 늘면 할당량과 검색 비용 문제가 생길 수 있습니다.
- 브라우저 데이터 삭제, 시크릿 모드, 저장 공간 제한 시 로컬 기록이 사라질 수 있습니다.

## GitHub와 전달 ZIP

GitHub 저장소에는 재현 가능한 소스만 올립니다. `README.md`, `BACKEND.md`, `.env.example`, `.python-version`, `requirements.txt`, `manage.py`, `config/`, `api/`, `index.html`, `static/`, `.nojekyll`, `Code.gs`와 마이그레이션은 포함합니다.

다음 항목은 개발 PC에서 다시 만들거나 실행 중 생성되는 파일이므로 커밋하지 않습니다.

- `.venv/`, `venv/`, `env/` 가상환경
- `.env`와 실제 비밀값
- `db.sqlite3`, 저널 파일과 사용자·활동·완주 로컬 데이터
- `__pycache__/`, 테스트·커버리지 캐시, 로그, 업로드 `media/`, `collectstatic` 산출물
- `hondigil-*.zip` 같은 전달용 압축 파일

저장소에 올리기 전 `git status --short`로 스테이징 범위를 확인합니다. 전달 ZIP은 GitHub 소스와 별도로 만들고, 위 런타임 파일과 `.git/`, 기존 ZIP 및 생성 중인 ZIP 자체를 제외합니다.

## 운영 전 반드시 수정할 보안·개인정보 항목

1. HTML 내부의 데모 관리자 암호와 클라이언트 단독 권한 판단을 제거하고, 검증된 서버 인증·세션·역할 권한으로 교체합니다.
2. 공개 Apps Script 엔드포인트에 서버 측 요청 제한, 봇 방어, 모니터링과 경보를 추가합니다. 정적 HTML에 넣는 값은 비밀 API 키가 될 수 없습니다.
3. GPS, 닉네임, 사진을 받는 목적·보관 기간·삭제 방법·제3자 제공 여부를 개인정보 처리방침과 화면 동의 문구에 정확히 반영합니다.
4. 필요한 최소 데이터만 수집합니다. 현재 코드는 비밀번호, 토큰, 쿠키, 사진 원본 필드를 거부하지만 운영 데이터 스키마도 별도로 검토해야 합니다.
5. 스프레드시트 공유 권한을 최소화하고 담당자 계정에 다중 인증을 적용합니다. 시트 공개 공유를 사용하지 않습니다.
6. 데이터 보존·파기 주기, 사용자 삭제 요청 처리, 백업 접근 권한과 감사 로그 정책을 마련합니다.
7. GPS 인증 반경과 테스트 우회 설정을 운영 배포 전에 다시 확인하고 개발 모드를 비활성화합니다.
8. CSP(Content Security Policy), 외부 CDN 고정 버전/SRI, 보안 헤더는 실제 호스팅 환경에서 설정합니다.
9. 외부 길찾기 링크는 새 창 보안 속성과 URL 허용 목록을 적용하고 사용자 입력 URL을 그대로 열지 않습니다.
10. 정기적으로 의존성, 접근 권한, Apps Script 배포 사용자, 오류 로그와 비정상 트래픽을 점검합니다.

## 인수 테스트 체크리스트

### 제작 시 자동 점검 결과

- [x] Python 3.14.6·Django 6.0.7 환경에서 Django 모델·API·삭제 범위·요청 제한 테스트 13개가 통과했다.
- [x] 실제 개발 서버에서 익명 세션 생성 → 코스 시작 → 출발 위치 → 사진 메타데이터 → 도착 위치 → 완주 저장 → 사용자 삭제 흐름을 확인했다.
- [x] `static/assets/js/`의 ES 모듈 문법, Django 시스템 검사, 마이그레이션 누락과 Python 의존성 충돌이 없음을 확인했다.
- [x] `Code.gs`를 JavaScript 문법으로 파싱했다.
- [x] 정상 `course_viewed` 이벤트의 스키마 정규화를 확인했다.
- [x] 허용 목록 밖 이벤트가 `EVENT_NOT_ALLOWED`로 거부되는 것을 확인했다.
- [x] `photoBase64` 같은 민감 데이터 키가 `SENSITIVE_DATA_REJECTED`로 거부되는 것을 확인했다.
- [x] 모의 시트에서 같은 `requestId`를 두 번 처리해 행이 한 번만 추가되는 것을 확인했다.
- [x] 결과 파일의 UTF-8 인코딩과 공백 오류(`git diff --check`)를 확인했다.

위 자동 점검은 로컬 모의 환경의 단위 확인입니다. 실제 Apps Script 권한, 배포 리디렉션/CORS, Google 계정 정책, 모바일 GPS와 카메라 동작은 아래 체크리스트로 배포 환경에서 별도 확인해야 합니다.

### 이번 제작에서 직접 확인한 웹페이지 결과

- [x] 최초 닉네임 화면, 빈 입력 오류, 닉네임 저장과 새로고침 후 홈 복원을 확인했다.
- [x] 걷기/러닝·거리 복합 필터가 6개 코스를 예상한 2개 결과로 줄이는 것을 확인했다.
- [x] 코스 상세의 Leaflet 지도, OpenStreetMap 타일, 경로선, 출발·도착 마커를 확인했다.
- [x] 코스 시작 뒤 경과 시간이 증가하고 새로고침 뒤 같은 시작 시각과 진행 상태가 복원되는 것을 확인했다.
- [x] GPS 권한 요청 전 목적 안내와 개발용 출발·도착 인증, 미인증 완주 버튼 차단을 확인했다.
- [x] 개발 모드 전체 인증 뒤 완주 결과와 완주 기록 저장, 나의 제주방 누적 통계를 확인했다.
- [x] 로컬 맛집 카드, 비어 있지 않은 네이버·카카오 길찾기 URL, 맛집 클릭 기록을 확인했다.
- [x] 닉네임 변경, 닉네임 삭제 후 등록 화면 복귀, 재등록 뒤 기존 완주 기록 유지를 확인했다.
- [x] 관리자 로그인 실패·성공, 세션 재진입, 로그아웃, 로컬 통계 표시를 확인했다.
- [x] 390×844 모바일에서 하단 메뉴와 안전 여백, 1440×900 PC에서 상단 메뉴와 1040px 최대 폭, 가로 넘침 없음, 콘솔 오류 없음을 확인했다.

직접 확인하지 못한 항목도 있습니다. 실제 휴대전화의 GPS 허용·거부와 거리 초과, 카메라/파일 선택기의 사진 미리보기, Safari·Edge·Samsung Internet 실기기, 외부 지도 앱 전환, 실제 Apps Script 배포와 Google Sheets 쓰기는 각 운영 환경에서 추가 확인해야 합니다. 제작 테스트 환경에서는 `file://` 페이지 직접 열기가 제한되어 더블클릭 실행도 별도로 자동화하지 못했습니다. 개발용 인증은 실제 GPS 성공을 의미하지 않습니다.

### 기본 저장과 화면 이동

- [ ] 저장된 데이터가 없는 첫 접속에서 닉네임 등록 화면이 나온다.
- [ ] 닉네임을 저장하면 홈으로 이동하고 새로고침 뒤 등록 화면을 건너뛴다.
- [ ] 닉네임 변경이 홈과 나의 제주방에 즉시 반영된다.
- [ ] 기록 초기화와 전체 브라우저 데이터 삭제 전에 확인 창이 나온다.
- [ ] 손상된 `localStorage` JSON이 있어도 화면이 멈추지 않고 안전한 초기값으로 복구된다.
- [ ] 하단 네 메뉴가 올바른 화면으로 이동하고 현재 메뉴를 텍스트로 구분한다.

### 코스와 지도

- [ ] 걷기/러닝, 거리, 난이도 필터 조합이 예상대로 동작한다.
- [ ] 모든 코스 카드의 상세 버튼이 해당 코스로 이동한다.
- [ ] Leaflet 지도와 코스 경로가 한 번만 초기화되고 화면 재진입 때 깨지지 않는다.
- [ ] 외부 타일이 차단되어도 상세 텍스트와 코스 시작 기능을 사용할 수 있다.

### 진행, GPS, 사진, 완주

- [ ] 코스를 시작하고 새로고침해도 코스명, 시작 시각, 인증 상태가 복구된다.
- [ ] GPS 요청 전에 사용 목적을 안내한다.
- [ ] 위치 권한 허용 시 로딩 후 성공 또는 거리 초과 결과를 보여 준다.
- [ ] 위치 권한 거부/시간 초과/미지원 시 설정 방법을 포함한 오류 문구를 보여 준다.
- [ ] 개발용 위치 인증 버튼이 개발 모드에서만 보이고 운영 설정에서는 비활성화된다.
- [ ] 사진 선택 후 미리보기가 나오고 삭제·다시 선택이 된다.
- [ ] 사진 원본/Base64가 `localStorage`나 Sheets 이벤트에 저장되지 않는다.
- [ ] 출발, 도착, 사진 인증 중 하나라도 없으면 완주 저장이 차단된다.
- [ ] 세 조건을 모두 만족하면 완주 기록이 한 번만 저장되고 결과 화면에 값이 맞게 나온다.
- [ ] 중단 확인 후 진행 상태가 정리된다.

### 맛집, 기록, 관리자

- [ ] 완주 코스에 가까운 맛집 카드가 표시된다.
- [ ] 네이버·카카오 길찾기 링크가 빈 링크 없이 올바른 새 페이지를 연다.
- [ ] 맛집 클릭과 길찾기 클릭이 로컬 이벤트에 기록된다.
- [ ] 나의 제주방의 완료 코스 수, 누적 거리, 최근 기록이 저장값과 일치한다.
- [ ] 관리자 비밀번호 성공·실패, 새로고침 후 세션 유지, 로그아웃을 각각 확인한다.
- [ ] 관리자 통계에서 방문, 코스 시작, 완주, 위치/사진 성공률, 맛집 클릭이 예상 이벤트와 일치한다.

### 폐기된 Apps Script 정리

- [ ] 기존 웹 앱 배포를 중지하고 수집 토큰·스크립트 URL을 폐기한다.
- [ ] 기존 Sheets의 `latitude`, `longitude`, `accuracy_m`, `nickname`, `user_agent`, `destination_url` 데이터를 삭제한다.
- [ ] 신규 이벤트는 Apps Script가 아니라 동의 기반 Django 수집 API로만 들어오는지 확인한다.

### 레거시 Apps Script 연동 기록

- [ ] URL이 비어 있고 전송이 꺼져 있어도 모든 로컬 기능이 정상 동작한다.
- [ ] `doGet` 웹 앱 URL을 열면 `ok: true` JSON이 나온다.
- [ ] 수집 토큰을 설정하지 않은 쓰기 요청이 `EVENT_INGEST_FORBIDDEN`으로 거부된다.
- [ ] 정상 이벤트가 `Events` 시트의 올바른 열에 한 행으로 추가된다.
- [ ] 같은 `requestId`를 두 번 보내도 행이 하나만 추가되고 두 번째 응답에 `duplicate: true`가 나온다.
- [ ] 다른 익명 ID의 서명 토큰이나 다른 payload를 사용한 재전송이 거부된다.
- [ ] 허용하지 않은 이벤트, 잘못된 좌표, 사진 원본 필드가 거부된다.
- [ ] 네트워크 실패가 사용자 흐름을 막지 않고 요청이 대기열에 남는다.
- [ ] 온라인 복귀 또는 다음 접속 시 같은 `requestId`로 재전송되고 성공 후 대기열에서 제거된다.
- [ ] 동시 요청에서 시트 행이 섞이거나 중복되지 않는다.
- [ ] 신뢰 가능한 서버에서 `/exec` 최신 배포의 JSON 응답을 읽는다.

### Django API 연동

- [ ] `/api/v1/health/`와 `bootstrap/` 성공 뒤 익명 세션과 CSRF 쿠키가 생성된다.
- [ ] Django 연결 시 코스·맛집이 서버 데이터로 갱신되고 활동 시작·중단이 같은 익명 세션에 저장된다.
- [ ] 출발·도착 위치가 서버 좌표와 반경으로 다시 검증되고 사진 원본 없이 메타데이터만 기록된다.
- [ ] 모든 인증 뒤 완주가 한 번만 저장되며 새로고침 뒤 서버 기록과 로컬 화면이 일치한다.
- [ ] 서버 또는 네트워크 장애 시 로컬 화면 흐름을 유지하고 재연결 뒤 동기화한다.
- [ ] `DEVELOPMENT_MODE`와 `ALLOW_LOCATION_TEST`가 `false`일 때 모든 위치·완주 우회 버튼이 보이지 않는다.

### 브라우저와 배포

- [ ] Windows Chrome/Edge, macOS Chrome/Safari에서 주요 흐름을 확인한다.
- [ ] iPhone Safari, Android Chrome, Samsung Internet에서 주요 흐름을 확인한다.
- [ ] 320px 폭, 태블릿, 데스크톱에서 가로 스크롤이나 잘린 버튼이 없다.
- [ ] 하단 고정 메뉴가 본문과 iPhone safe area를 가리지 않는다.
- [ ] 키보드만으로 버튼과 입력 요소에 접근할 수 있고 포커스가 보인다.
- [ ] 모션 감소 설정에서 불필요한 전환이 줄어든다.
- [ ] GitHub Pages 또는 Cloudflare Pages의 HTTPS 주소에서 GPS 권한이 정상 요청된다.
- [ ] 브라우저 Console에 처리되지 않은 JavaScript 오류가 없다.

## 운영 메모

- `Code.gs` 이벤트 수집은 폐기되었습니다. 신규 배포나 재활성화를 하지 않습니다.
- Apps Script 성공 응답에도 본문 안의 `ok`와 `accepted`를 확인합니다. `ContentService` 응답은 애플리케이션 오류별 HTTP 상태 코드를 세밀하게 설정할 수 없어 `status` 값을 JSON에 함께 반환합니다.
- 수집기는 요청 본문을 로그에 남기지 않고, 시트에 쓰기 전 사용자 문자열의 수식 시작 문자를 무력화합니다.
- 서버가 익명 ID를 대신 만든 경우 응답의 `anonymousIdGenerated: true`, `anonymousId`, `anonymousToken`을 반환합니다. 신뢰 가능한 호출 서버는 재시도와 소유권 검증을 위해 ID와 토큰을 함께 보관합니다.
- 대규모 운영으로 확장할 때는 인증, 데이터베이스, 비동기 이벤트 큐, 관측성, 삭제 API를 갖춘 백엔드로 이전하세요.
