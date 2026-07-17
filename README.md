# 혼디길 MVP

제주에서 가볍게 걷고 쉬며, 완주 기록과 주변 로컬 맛집을 만나는 모바일 우선 웹페이지입니다. `index.html`은 별도 빌드 없이 브라우저 `localStorage`를 먼저 사용하는 오프라인 우선 화면으로 동작합니다. Django 백엔드에서 실행하면 같은 화면이 `/api/v1` 연결을 확인한 뒤 익명 세션, 코스·맛집, 활동 시작·중단, 위치·사진 메타데이터 인증, 완주 기록과 이벤트를 서버에도 동기화하고 Django 관리자 기능을 제공합니다.

백엔드 설치와 실행은 [BACKEND.md](BACKEND.md)를 먼저 확인해 주세요. 권장 실행 주소는 `http://127.0.0.1:8000/`이며, Django는 기존 `index.html`을 시작 화면으로 그대로 제공합니다.

네트워크 또는 백엔드 연결이 끊겨도 화면의 로컬 상태를 유지해 기본 흐름을 계속 사용할 수 있으며, 다시 연결되면 서버 상태를 조회하고 보낼 수 있는 변경을 동기화합니다. 이 동작은 같은 브라우저의 익명 세션을 위한 것으로 회원 계정이나 기기 간 동기화는 아닙니다. Google Sheets 이벤트 수집은 **선택 기능**이며, Apps Script를 설치하지 않거나 URL을 비워 둬도 로컬 기능과 Django 연동은 동작합니다.

## 파일 구성

| 파일 | 역할 |
| --- | --- |
| `index.html` | 화면 구조와 분리된 정적 파일 경로를 담은 실행 진입점 |
| `static/assets/css/styles.css` | 2026-07-17 08:51:31 화면의 전체 UI/UX 스타일 |
| `static/assets/js/app.js` | 화면 렌더링, 상태, 지도, GPS와 사용자 이벤트 |
| `static/assets/js/core/geo.js` | 경로 디코딩과 거리 계산 로직 |
| `static/assets/js/data/` | 내비게이션, 코스, 경로와 식당 원본 데이터 |
| `static/assets/` | 혼디길 전용 제주 일러스트 등 로컬 정적 이미지 |
| `Code.gs` | 선택형 Google Apps Script 이벤트 수집 웹 앱 |
| `README.md` | 실행, 배포, Sheets 연동, 제한 및 테스트 안내 |
| `manage.py`, `config/`, `api/` | Django 설정, 데이터 모델, REST API, 관리자 및 자동 테스트 |
| `requirements.txt` | Python 3.14.6·Django 6.0.7 기준 고정 백엔드 의존성 |
| `.env.example` | 로컬·운영 환경 변수 예시 |
| `BACKEND.md` | 가상환경, DB, API, CSRF, 배포 준비 상세 안내 |

## 로컬에서 실행하기

### 빠른 확인

`index.html`을 더블 클릭해 브라우저에서 열면 닉네임 등록, 코스 탐색, 기록 저장 등 `localStorage` 기반 로컬 기능을 확인할 수 있습니다. 이 방식에서는 Django 세션·API·관리자 기능을 사용하지 않습니다.

다만 위치 권한은 브라우저 정책상 `file://` 주소에서 제한될 수 있습니다. GPS를 포함해 확인하려면 `localhost`로 실행하는 편이 안전합니다.

### 권장 실행 방법

백엔드까지 포함한 권장 실행 방법입니다.

```powershell
.\.venv\Scripts\Activate.ps1
python manage.py migrate
python manage.py seed_demo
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

1. `index.html`, `static/`, `Code.gs`, `README.md`를 저장소 최상위에 올립니다.
2. GitHub 저장소의 **Settings → Pages**로 이동합니다.
3. 배포 소스를 **Deploy from a branch**로 선택합니다.
4. 사용할 브랜치와 `/ (root)` 폴더를 선택해 저장합니다.
5. 표시된 `https://<계정>.github.io/<저장소>/` 주소에서 확인합니다.

`Code.gs`와 Django 백엔드는 GitHub Pages에서 실행되지 않습니다. Apps Script는 편집기에, Django는 Python을 실행할 수 있는 호스팅에 각각 별도로 배포해야 합니다.

### Cloudflare Pages

Git 저장소를 연결하는 경우 다음처럼 설정합니다.

- Framework preset: `None`
- Build command: 비움
- Build output directory: `.`
- Root directory: 저장소 최상위

또는 Cloudflare Pages의 정적 파일 직접 업로드 기능으로 세 파일이 있는 폴더를 올립니다. 배포 뒤 발급된 HTTPS 주소에서 GPS 권한, 외부 링크, 모바일 하단 메뉴를 다시 확인합니다.

## Google Sheets 이벤트 수집 구조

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

## Apps Script 설치 및 배포

### 1. 스프레드시트와 스크립트 만들기

1. 새 Google 스프레드시트를 만듭니다.
2. **확장 프로그램 → Apps Script**를 엽니다.
3. 기본 `Code.gs` 내용을 지우고 이 폴더의 `Code.gs` 전체를 붙여 넣어 저장합니다.
4. 함수 목록에서 `setupSheets`를 선택해 한 번 실행합니다.
5. 첫 실행 권한 요청을 승인합니다.
6. 스프레드시트에 `Events` 시트와 20개 열이 생겼는지 확인합니다.

`setupSheets()`는 웹 앱 실행 때 대상 시트를 안정적으로 찾도록 현재 스프레드시트 ID를 Script Properties의 `SPREADSHEET_ID`에 저장합니다. 스프레드시트에 바인딩하지 않은 독립 Apps Script 프로젝트라면 실행 전에 **프로젝트 설정 → 스크립트 속성**에 `SPREADSHEET_ID`를 직접 추가합니다. 값은 스프레드시트 URL의 `/d/`와 `/edit` 사이 문자열입니다.

### 2. 웹 앱 배포

1. Apps Script 우측 상단의 **배포 → 새 배포**를 누릅니다.
2. 유형으로 **웹 앱**을 선택합니다.
3. 실행 사용자는 **나**로 설정합니다.
4. 접근 권한은 정적 웹페이지에서 이벤트를 받을 수 있는 범위로 설정합니다. 공개 MVP 테스트라면 일반적으로 **모든 사용자**가 필요합니다.
5. 배포하고 권한을 승인합니다.
6. 발급된 `/exec`로 끝나는 웹 앱 URL을 복사합니다. `/dev` URL은 편집 권한이 있는 개발 테스트용이므로 정적 배포에 사용하지 않습니다.

코드를 수정한 뒤에는 **배포 → 배포 관리 → 수정 → 새 버전**으로 다시 배포해야 운영 `/exec` 주소에 반영됩니다.

### 3. `index.html`에 URL 설정

`index.html`의 JavaScript 시작 부분에 있는 `APP_CONFIG` 설정 객체에서 `APPS_SCRIPT_URL`을 검색합니다.

```javascript
const APP_CONFIG = {
  APPS_SCRIPT_URL: 'https://script.google.com/macros/s/배포_ID/exec',
  DJANGO_API_URL: '/api/v1',
  DATA_SYNC_ENABLED: true,
  DEVELOPMENT_MODE: false,
  ALLOW_LOCATION_TEST: false,
  ADMIN_ENABLED: false,
  GPS_RADIUS_METERS: 250
};
```

- `APP_CONFIG.APPS_SCRIPT_URL`에 위에서 복사한 `/exec` URL을 넣습니다.
- `APP_CONFIG.DJANGO_API_URL`은 Django와 같은 출처에서 실행할 때 기본값 `/api/v1`을 사용합니다. 별도 출처의 API를 사용하면 전체 HTTPS 주소와 서버 CORS·CSRF 설정을 함께 바꿉니다.
- `APP_CONFIG.DATA_SYNC_ENABLED`는 Django 또는 Apps Script로 서비스 이벤트를 보낼 때 `true`로 둡니다.
- Apps Script URL이 빈 문자열이면 Sheets 전송만 건너뜁니다. Django 핵심 데이터 연동은 `DJANGO_API_URL`과 백엔드 연결 상태에 따라 별도로 동작합니다.
- 개발 중 모든 이벤트 전송을 끄려면 `DATA_SYNC_ENABLED`를 `false`로 바꿉니다.

| 설정 | 의미 | 운영 권장값 |
| --- | --- | --- |
| `APP_CONFIG.APPS_SCRIPT_URL` | 배포된 Apps Script `/exec` 주소 | 실제 URL |
| `APP_CONFIG.DJANGO_API_URL` | 익명 세션과 코스·활동·인증·완주 API 기본 주소 | 같은 출처는 `/api/v1` |
| `APP_CONFIG.DATA_SYNC_ENABLED` | Django·Sheets 이벤트 전송 사용 여부 | 연동 시 `true` |
| `APP_CONFIG.DEVELOPMENT_MODE` | 전체 인증 흐름을 빠르게 시험하는 개발 기능 표시 | `false` |
| `APP_CONFIG.ALLOW_LOCATION_TEST` | 실제 GPS 없이 위치 인증하는 테스트 버튼 허용 | `false` |
| `APP_CONFIG.ADMIN_ENABLED` | 관리자 데모 화면 진입 허용 | 인증 교체 전 `false` 권장 |
| `APP_CONFIG.GPS_RADIUS_METERS` | 출발·도착 좌표 인증 반경(미터) | 현장 측정 후 결정 |

`DEVELOPMENT_MODE`와 `ALLOW_LOCATION_TEST`의 기본값은 모두 `false`입니다. 실제 GPS 없이 위치 인증과 완주 흐름을 로컬에서만 시험할 때 두 값을 잠시 `true`로 바꿀 수 있습니다. 이 우회는 실제 위치 검증이 아니므로 테스트를 마친 즉시 둘 다 `false`로 되돌리고, `true`인 파일을 공개 저장소나 운영 배포에 올리지 않습니다.

설정 이름은 배포본 `index.html`에서 대문자 문자열로 검색하면 바로 찾을 수 있습니다. 비밀 키를 URL이나 HTML 요소, 화면 텍스트에 넣지 마세요.

### 4. 브라우저 전송 형식

Apps Script `ContentService`는 코드에서 임의의 CORS 응답 헤더를 설정할 수 없습니다. 그래서 프런트엔드는 CORS 사전 요청(preflight)이 생기지 않도록 JSON 문자열을 `text/plain`으로 전송합니다.

```javascript
fetch(APP_CONFIG.APPS_SCRIPT_URL, {
  method: 'POST',
  headers: { 'Content-Type': 'text/plain;charset=utf-8' },
  body: JSON.stringify({
    schemaVersion: 1,
    requestId: 'req_브라우저에서_생성한_UUID',
    eventType: 'course_viewed',
    anonymousId: 'anon_브라우저에서_생성한_UUID',
    nickname: '혼디러',
    occurredAt: new Date().toISOString(),
    data: { courseId: 'course-aewol', page: 'course-detail' }
  })
});
```

`application/json`이나 사용자 정의 헤더를 추가하면 브라우저가 `OPTIONS` preflight를 보내 Apps Script 웹 앱에서 실패할 수 있습니다. 문제가 생기면 다음을 확인합니다.

- URL이 `/exec`로 끝나는 최신 배포 URL인지
- 웹 앱 접근 권한이 현재 테스트 대상에게 열려 있는지
- 요청의 `Content-Type`이 `text/plain;charset=utf-8`인지
- 브라우저 개발자 도구의 Network와 Console에 리디렉션 또는 CORS 오류가 있는지

운영 환경에서 브라우저/조직 정책 때문에 응답 읽기가 계속 차단되면 같은 도메인의 서버리스 프록시를 두는 방식이 더 안정적입니다. `mode: 'no-cors'`는 응답과 성공 여부를 읽을 수 없으므로 신뢰성 있는 운영 수집 해결책으로 간주하지 않습니다.

### 5. 중복과 재전송

- 각 전송은 브라우저에서 만든 고유 `requestId`를 포함합니다.
- 실패한 요청을 재시도할 때는 **새 ID를 만들지 말고 같은 `requestId`**를 사용합니다.
- Apps Script는 `ScriptLock`을 잡은 상태에서 `request_id` 열을 확인하고 같은 요청을 한 번만 기록합니다.
- URL이 없거나 네트워크가 실패해도 사용자 화면 흐름을 막지 않아야 합니다. 프런트엔드 대기열에 보관한 뒤 다음 접속 또는 온라인 복귀 때 다시 시도합니다.
- Apps Script 또는 Sheets 할당량을 넘는 대규모 트래픽용 구조는 아닙니다.

## 관리자 비밀번호 데모 설정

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
- 코스·맛집 데이터는 `static/assets/js/data/`와 `seed_demo`에 포함된 MVP 샘플이며 실시간 영업 정보가 아닙니다.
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

GitHub 저장소에는 재현 가능한 소스만 올립니다. `README.md`, `BACKEND.md`, `.env.example`, `.python-version`, `requirements.txt`, `manage.py`, `config/`, `api/`, `index.html`, `static/`, `Code.gs`와 마이그레이션은 포함합니다.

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
- [x] `static/assets/js/`의 JavaScript 문법, Django 시스템 검사, 마이그레이션 누락과 Python 의존성 충돌이 없음을 확인했다.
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

### Apps Script 연동

- [ ] URL이 비어 있고 전송이 꺼져 있어도 모든 로컬 기능이 정상 동작한다.
- [ ] `doGet` 웹 앱 URL을 열면 `ok: true` JSON이 나온다.
- [ ] 정상 이벤트가 `Events` 시트의 올바른 열에 한 행으로 추가된다.
- [ ] 같은 `requestId`를 두 번 보내도 행이 하나만 추가되고 두 번째 응답에 `duplicate: true`가 나온다.
- [ ] 허용하지 않은 이벤트, 잘못된 좌표, 사진 원본 필드가 거부된다.
- [ ] 네트워크 실패가 사용자 흐름을 막지 않고 요청이 대기열에 남는다.
- [ ] 온라인 복귀 또는 다음 접속 시 같은 `requestId`로 재전송되고 성공 후 대기열에서 제거된다.
- [ ] 동시 요청에서 시트 행이 섞이거나 중복되지 않는다.
- [ ] `/exec` 최신 배포에서 CORS/리디렉션 오류 없이 응답을 읽는다.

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

- Apps Script 성공 응답에도 본문 안의 `ok`와 `accepted`를 확인합니다. `ContentService` 응답은 애플리케이션 오류별 HTTP 상태 코드를 세밀하게 설정할 수 없어 `status` 값을 JSON에 함께 반환합니다.
- 수집기는 요청 본문을 로그에 남기지 않고, 시트에 쓰기 전 사용자 문자열의 수식 시작 문자를 무력화합니다.
- 서버가 익명 ID를 대신 만든 경우 응답의 `anonymousIdGenerated: true`와 `anonymousId`를 반환합니다. 정상 프런트엔드는 재시도와 기록 연결을 위해 브라우저에서 먼저 익명 ID를 만들고 보관하는 것이 좋습니다.
- 대규모 운영으로 확장할 때는 인증, 데이터베이스, 비동기 이벤트 큐, 관측성, 삭제 API를 갖춘 백엔드로 이전하세요.
