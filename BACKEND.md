# 혼디길 Django 백엔드

이 프로젝트는 Python 3.14.6과 Django 6.0.7을 기준으로 합니다. 아래 명령은 압축을 푼 프로젝트 루트에서 Windows PowerShell로 실행합니다.

## 1. 개발 환경 준비

가상환경이 없다면 한 번만 생성합니다.

~~~powershell
Set-Location "C:\path\to\hondigil"
py -3.14 -m venv .venv
~~~

가상환경을 활성화하고 고정된 의존성을 설치합니다.

~~~powershell
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install -r requirements.txt
python -m django --version
~~~

정상 설치 기준 출력은 각각 `Python 3.14.6`, `6.0.7`입니다. 시스템에 다른 Python이 함께 설치되어 있어도 이후 명령은 활성화된 `.venv`의 `python`으로 실행합니다.

PowerShell 실행 정책 때문에 활성화가 거부될 때는 현재 창에만 적용되는 정책을 설정한 뒤 다시 시도합니다.

~~~powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
~~~

새 PowerShell 창을 열 때마다 활성화 명령을 다시 실행해야 합니다. 가상환경을 종료하려면 deactivate를 입력합니다.

## 2. 환경 변수

예시 파일을 복사해 로컬 전용 .env를 만듭니다.

~~~powershell
Copy-Item .env.example .env
~~~

.env의 주요 값은 다음과 같습니다.

| 변수 | 설명 |
| --- | --- |
| SECRET_KEY | 세션과 서명에 사용하는 비밀값. 운영 환경에서는 길고 무작위인 새 값 사용 |
| DEBUG | 로컬 개발은 True, 운영은 반드시 False |
| ALLOWED_HOSTS | 요청을 허용할 호스트 이름·IP를 쉼표로 구분 |
| PUBLIC_FRONTEND_URL | 운영 API 루트에서 리디렉션할 정적 프런트엔드 HTTPS 주소 |
| CORS_ALLOWED_ORIGINS | 별도 출처에서 API를 호출할 프런트엔드 주소를 쉼표로 구분 |
| CSRF_TRUSTED_ORIGINS | 신뢰할 쓰기 요청 출처를 스킴과 함께 쉼표로 구분 |
| GPS_RADIUS_METERS | 출발·도착 위치 인증의 허용 반경(미터) |
| EVENT_INGEST_THROTTLE_RATE | 세션 기반 이벤트 수집 API의 IP별 추가 요청 제한. 기본값은 `120/hour` |
| API_WRITE_THROTTLE_RATE | 활동·프로필 쓰기 API 제한. 기본값은 `120/hour` |
| TRUSTED_PROXY_COUNT | 신뢰할 역방향 프록시 hop 수. 로컬은 0, 현재 Render 구성은 1 |
| ANALYTICS_RETENTION_DAYS | 이벤트·인증 시도 원본 보관 기간. 기본값은 180일 |
| SESSION_COOKIE_AGE | 삭제·철회 권리를 유지할 일반 세션 수명. 운영값은 보관 기간 이상(현재 187일) |
| ADMIN_SESSION_AGE | 관리자 세션 만료 시간(초). 기본값은 8시간 |
| SESSION_COOKIE_SECURE | HTTPS에서만 세션 쿠키를 보낼지 여부 |
| CSRF_COOKIE_SECURE | HTTPS에서만 CSRF 쿠키를 보낼지 여부 |

개발용 SECRET_KEY도 공유 저장소에 올리지 않는 것이 좋습니다. 새 키는 다음처럼 생성할 수 있습니다.

~~~powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
~~~

## 3. 데이터베이스와 데모 데이터

마이그레이션을 적용합니다.

~~~powershell
python manage.py migrate
python manage.py createcachetable
~~~

정적 웹 카탈로그의 코스 30개·맛집 30개와 코스-맛집 관계를 검증한 뒤 DB에 동기화합니다.

~~~powershell
python manage.py seed_web_catalog
~~~

`seed_web_catalog`는 JavaScript를 실행하지 않는 제한된 리터럴 파서로 파일 크기·중첩·좌표·외래키·중복을 검증하고 하나라도 잘못되면 트랜잭션 전체를 취소합니다. 반복 실행해도 개수가 늘지 않으며 기존 사용자와 활동 기록은 삭제하지 않습니다. 운영 빌드는 `--deactivate-missing`으로 웹 카탈로그에서 빠진 항목만 비활성화합니다.

관리자 페이지(/admin/)에 로그인할 계정이 필요하면 슈퍼유저를 생성합니다.

~~~powershell
python manage.py createsuperuser
~~~

## 4. 개발 서버 실행

~~~powershell
python manage.py runserver 127.0.0.1:8000
~~~

브라우저에서 http://127.0.0.1:8000/을 엽니다. 종료는 서버를 실행한 PowerShell에서 Ctrl+C를 누릅니다. 다른 기기에서 접속하도록 0.0.0.0:8000에 바인딩할 경우 방화벽과 ALLOWED_HOSTS를 함께 점검하세요.

### 프런트엔드 연결과 오프라인 우선 동작

Django는 `/`에서 기존 `index.html`을 그대로 제공합니다. 프런트엔드는 브라우저 `localStorage`를 즉시 반영하는 오프라인 우선 방식이며, `/api/v1/health/`와 `bootstrap/`에 연결되면 다음 데이터를 Django API와 동기화합니다.

- 세션 쿠키에 연결된 익명 프로필과 닉네임
- 서버에서 조회한 코스·맛집 데이터
- 활동 시작·중단과 현재 진행 상태
- 출발·도착 GPS 검증 및 사진 메타데이터 인증
- 완주 기록·요약과 허용된 서비스 이벤트

통신이 일시적으로 실패하면 로컬 화면 상태를 유지해 기본 흐름을 계속 사용할 수 있고, 다시 연결되면 서버 상태를 조회하고 보낼 수 있는 변경을 반영합니다. 회원 계정이나 기기 간 동기화는 아니며, 브라우저 세션 쿠키와 로컬 저장소를 지우면 기존 연결을 잃을 수 있습니다. 사진 원본과 Base64는 API나 데이터베이스에 저장하지 않습니다.

같은 출처의 권장 실행에서는 `DJANGO_API_URL: '/api/v1'`을 그대로 사용합니다. 프런트엔드와 API를 서로 다른 출처에 배포할 때는 절대 HTTPS API 주소, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, 쿠키 보안 설정과 fetch의 credentials 정책을 함께 점검해야 합니다.

### 개발용 위치·완주 우회

`index.html`의 `APP_CONFIG.DEVELOPMENT_MODE`와 `APP_CONFIG.ALLOW_LOCATION_TEST` 기본값은 모두 `false`입니다. 실제 GPS 없이 화면 흐름만 로컬에서 시험해야 할 때에만 두 값을 잠시 `true`로 바꿉니다.

~~~javascript
DEVELOPMENT_MODE: true,
ALLOW_LOCATION_TEST: true,
~~~

이 기능은 실제 위치 검증이나 정상 완주 증명이 아닙니다. 테스트가 끝나면 두 값을 모두 `false`로 되돌리고, 우회가 활성화된 `index.html`을 공개 저장소나 운영 환경에 배포하지 않습니다.

## 5. 테스트와 점검

전체 Django 테스트와 기본 설정 검사를 실행합니다.

~~~powershell
python manage.py test
python manage.py check
~~~

운영 설정을 준비할 때는 배포 점검도 실행합니다.

~~~powershell
python manage.py check --deploy
~~~

## 6. API 개요

기본 주소는 http://127.0.0.1:8000/api/v1/입니다.

| 메서드·경로 | 용도 |
| --- | --- |
| GET bootstrap/ | 초기 데이터 조회와 csrftoken 쿠키 발급 |
| POST analytics/session/ | 선택 동의용 별도 익명 분석 프로필·동의 epoch 생성 |
| POST session/anonymous/ | 닉네임으로 익명 세션 시작 또는 갱신 |
| GET, PATCH, DELETE me/ | 현재 프로필 조회·수정·삭제 |
| DELETE me/nickname/ | 닉네임 초기화 |
| DELETE me/data/ | 현재 사용자의 활동·완주 데이터 삭제 |
| GET courses/, GET courses/<slug>/ | 코스 목록·상세 조회 |
| GET restaurants/?courseId=<slug> | 코스 주변 맛집 조회 |
| POST activities/ | 코스 활동 시작 |
| GET activities/active/ | 현재 진행 중인 활동 조회 |
| GET, DELETE activities/<uuid>/ | 활동 조회·취소 |
| POST activities/<uuid>/stop/ | 활동 종료 시각 기록 |
| POST activities/<uuid>/verify-location/ | 출발·도착 GPS 인증 |
| POST, DELETE activities/<uuid>/verify-photo/ | 사진 메타데이터 인증·취소 |
| POST activities/<uuid>/complete/ | 인증을 마친 활동 완주 |
| GET, DELETE completions/ | 완주 목록 조회·전체 삭제 |
| GET completions/<uuid>/ | 완주 상세 조회 |
| GET me/summary/ | 내 활동 요약 조회 |
| POST events/ | 현재 익명 세션 소유자의 이벤트 한 건 수집(CSRF·JSON 전용) |
| POST events/batch/ | 이벤트 최대 20개를 항목별 ACK와 함께 수집 |
| DELETE me/analytics/ | 기존 통계 삭제 후 동의를 유지하고 새 epoch 발급 |
| DELETE me/analytics/?withdraw=1 | 기존 통계 삭제와 동의 철회 |
| GET events/health/, GET health/ | 상태 확인 |

쓰기 API의 JSON 필드는 프런트엔드 호환을 위해 camelCase를 사용합니다. 예를 들어 활동 시작 요청은 {"courseId":"saryeoni"} 형식입니다.

## 7. PowerShell API·CSRF 예제

Django 세션을 사용하는 모든 POST, PATCH, DELETE 요청은 이벤트 수집을 포함해 같은 쿠키 세션과 X-CSRFToken 헤더를 함께 보내야 합니다. 먼저 bootstrap을 호출해 CSRF 쿠키를 받습니다.

~~~powershell
$apiBase = "http://127.0.0.1:8000/api/v1"
$cookieUri = [Uri]"http://127.0.0.1:8000/"

$bootstrapParams = @{
  Method = "Get"
  Uri = "$apiBase/bootstrap/"
  SessionVariable = "hondigilSession"
}
$bootstrap = Invoke-RestMethod @bootstrapParams
$csrfToken = $hondigilSession.Cookies.GetCookies($cookieUri)["csrftoken"].Value
~~~

같은 세션으로 익명 프로필을 만듭니다. 최초 생성은 HTTP 201, 이미 프로필이 있으면 닉네임을 갱신하고 HTTP 200을 반환합니다.

~~~powershell
$profileBody = @{
  nickname = "혼디러"
} | ConvertTo-Json

$profileParams = @{
  Method = "Post"
  Uri = "$apiBase/session/anonymous/"
  WebSession = $hondigilSession
  Headers = @{ "X-CSRFToken" = $csrfToken }
  ContentType = "application/json; charset=utf-8"
  Body = [Text.Encoding]::UTF8.GetBytes($profileBody)
}
$profile = Invoke-RestMethod @profileParams
~~~

데모 코스 활동을 시작하는 예입니다. 정상 응답은 HTTP 201이며 이미 활성 활동이 있으면 HTTP 409입니다.

~~~powershell
$activityBody = @{
  courseId = "saryeoni"
} | ConvertTo-Json

$activityParams = @{
  Method = "Post"
  Uri = "$apiBase/activities/"
  WebSession = $hondigilSession
  Headers = @{ "X-CSRFToken" = $csrfToken }
  ContentType = "application/json; charset=utf-8"
  Body = [Text.Encoding]::UTF8.GetBytes($activityBody)
}
$activity = Invoke-RestMethod @activityParams
$activity
~~~

위치 인증 요청은 target에 start 또는 finish를 사용합니다.

~~~powershell
$locationBody = @{
  target = "start"
  latitude = 33.4086
  longitude = 126.6414
  accuracyM = 15
} | ConvertTo-Json

$locationParams = @{
  Method = "Post"
  Uri = "$apiBase/activities/$($activity.id)/verify-location/"
  WebSession = $hondigilSession
  Headers = @{ "X-CSRFToken" = $csrfToken }
  ContentType = "application/json; charset=utf-8"
  Body = [Text.Encoding]::UTF8.GetBytes($locationBody)
}
Invoke-RestMethod @locationParams
~~~

쿠키나 헤더가 누락되면 쓰기 요청이 HTTP 403으로 거부될 수 있습니다. 브라우저에서 프런트엔드와 API 출처가 다르면 fetch에 credentials: "include"를 사용하고 CORS_ALLOWED_ORIGINS와 CSRF_TRUSTED_ORIGINS에도 정확한 프런트엔드 출처를 등록해야 합니다.

## 8. 운영 전 확인 사항

- DEBUG=False로 설정하고 SECRET_KEY를 별도의 비밀 저장소에서 주입합니다.
- ALLOWED_HOSTS, CORS_ALLOWED_ORIGINS, CSRF_TRUSTED_ORIGINS를 실제 도메인만 허용하도록 좁힙니다.
- HTTPS를 적용한 뒤 SESSION_COOKIE_SECURE=True와 CSRF_COOKIE_SECURE=True를 사용합니다. 운영 DB 연결은 `sslmode=require`가 강제됩니다.
- python manage.py collectstatic --noinput으로 정적 파일을 수집하고 staticfiles 디렉터리는 배포 산출물로 관리합니다.
- Django runserver는 개발용입니다. 운영에서는 역방향 프록시와 적절한 WSGI/ASGI 서버를 사용합니다.
- SQLite는 로컬·소규모 검증용으로 사용하고, 운영 트래픽과 동시 쓰기 요구에 맞는 데이터베이스와 백업 정책을 준비합니다.
- GPS와 사진 메타데이터는 개인정보가 될 수 있으므로 접근 통제, 보관 기간, 삭제 절차, 로그 마스킹을 점검합니다.
- API 요청 제한, 인증 시도 제한, 오류 모니터링과 정기 백업을 추가합니다.
- 관리자 KPI는 `/admin/analytics/`에서 확인하며 직원 계정에 전용 `api.view_analytics_dashboard` 권한을 부여합니다. 원본 이벤트 admin은 superuser만 접근합니다. 관리자 계정에는 호스팅 계층의 MFA·SSO·IP 제한을 함께 적용하는 것이 좋습니다.
- `render.yaml`의 일일 cron 또는 `python manage.py purge_analytics`를 매일 실행하고 PostgreSQL 백업·스냅샷도 180일 보관 한도를 넘지 않게 설정합니다. Render cron은 유료 서비스이므로 생성 전에 비용을 확인합니다.
- 레거시 Apps Script 배포를 중지하고 토큰과 URL을 폐기하며 기존 Sheets의 정밀 위치·닉네임·User-Agent·목적지 URL 열을 삭제합니다.
- 배포 전에 migrate, createcachetable, seed_web_catalog, test, check --deploy를 순서대로 확인합니다.

### 분석 데이터 보관 정리

~~~powershell
python manage.py purge_analytics
~~~

이 명령은 보관 기간이 지난 이벤트와 위치 인증 시도, 만료 세션, 더 이상 제품 기록과 연결되지 않은 빈 익명 프로필을 삭제합니다. 운영 스케줄러에서 하루 한 번 실행하세요.

## 9. GitHub와 전달 파일

GitHub에는 실행 환경이 아니라 재현 가능한 소스를 커밋합니다. 다음 파일과 디렉터리는 저장소에 포함합니다.

- `manage.py`, `config/`, `api/`와 마이그레이션
- `requirements.txt`, `.python-version`, `.env.example`
- `index.html`, `_headers`, `static/`, `render.yaml`, `Code.gs`, `README.md`, `BACKEND.md`

다음 항목은 커밋하지 않습니다.

- `.venv/`, `venv/`, `env/`
- 실제 비밀값이 들어 있는 `.env`
- `db.sqlite3`, `db.sqlite3-journal`
- `__pycache__/`, `.wrangler/`, 테스트·커버리지 캐시, 로그, `media/`, 생성된 `staticfiles/`
- `hondigil-*.zip` 같은 전달용 압축 파일

현재 `.gitignore`는 가상환경, `.env`, SQLite DB, 캐시와 생성 정적 파일을 제외합니다. ZIP은 사용자가 별도로 받을 전달물이므로 `git add -A`로 함께 올리지 말고, 커밋 전에 `git status --short`로 포함 목록을 확인합니다. 전달 ZIP에도 `.git/`, 가상환경, 실제 `.env`, DB, 캐시, 업로드·로그, 기존 ZIP과 생성 중인 ZIP 자체를 넣지 않습니다.
