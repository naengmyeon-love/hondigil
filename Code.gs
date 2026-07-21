/**
 * 혼디길 MVP - 선택형 Google Apps Script 이벤트 수집기
 *
 * 이 파일은 Google 스프레드시트에 바인딩된 Apps Script 프로젝트의
 * Code.gs에 붙여 넣어 사용합니다. 정적 index.html은 이 백엔드 없이도
 * 동작하며, 연동을 켠 경우에만 아래 웹 앱으로 이벤트를 보냅니다.
 */

const APP = Object.freeze({
  // Deprecated in favour of the consent-gated Django/PostgreSQL collector.
  // Keep false even if an older deployment still has an ingest token configured.
  LEGACY_EVENT_INGEST_ENABLED: false,
  SHEET_NAME: 'Events',
  TIME_ZONE: 'Asia/Seoul',
  LOCALE: 'ko_KR',
  MAX_BODY_BYTES: 50 * 1024,
  MAX_DATA_JSON_CHARS: 12 * 1024,
  LOCK_TIMEOUT_MS: 5000,
  SCHEMA_VERSION: 1,
  COURSE_EVENTS: Object.freeze([
    'course_viewed',
    'course_started',
    'start_verified',
    'finish_verified',
    'photo_verified',
    'course_completed'
  ]),
  RESTAURANT_EVENTS: Object.freeze([
    'restaurant_clicked',
    'directions_clicked'
  ]),
  ALLOWED_EVENTS: Object.freeze([
    'user_registered',
    'user_visited',
    'course_viewed',
    'course_started',
    'start_verified',
    'finish_verified',
    'photo_verified',
    'course_completed',
    'restaurant_clicked',
    'directions_clicked'
  ]),
  HEADERS: Object.freeze([
    'received_at',
    'occurred_at',
    'request_id',
    'event_type',
    'anonymous_id',
    'nickname',
    'course_id',
    'course_name',
    'restaurant_id',
    'restaurant_name',
    'result',
    'latitude',
    'longitude',
    'accuracy_m',
    'target',
    'destination_url',
    'page',
    'user_agent',
    'schema_version',
    'data_json',
    'payload_hash'
  ])
});

const PROPERTY_KEYS = Object.freeze({
  SPREADSHEET_ID: 'SPREADSHEET_ID',
  ADMIN_LOGIN_ENABLED: 'ADMIN_LOGIN_ENABLED',
  ADMIN_PASSWORD_SETUP_VALUE: 'ADMIN_PASSWORD_SETUP_VALUE',
  ADMIN_PASSWORD_SALT: 'ADMIN_PASSWORD_SALT',
  ADMIN_PASSWORD_HASH: 'ADMIN_PASSWORD_HASH',
  EVENT_INGEST_ENABLED: 'EVENT_INGEST_ENABLED',
  EVENT_INGEST_TOKEN_SETUP_VALUE: 'EVENT_INGEST_TOKEN_SETUP_VALUE',
  EVENT_INGEST_TOKEN_SALT: 'EVENT_INGEST_TOKEN_SALT',
  EVENT_INGEST_TOKEN_HASH: 'EVENT_INGEST_TOKEN_HASH',
  ANONYMOUS_SIGNING_SECRET: 'ANONYMOUS_SIGNING_SECRET'
});

/**
 * 웹 앱 상태 확인용 엔드포인트입니다.
 * 시트 ID, 비밀번호 설정값 같은 내부 정보는 반환하지 않습니다.
 */
function doGet() {
  return jsonResponse_({
    ok: false,
    code: 'COLLECTOR_RETIRED',
    status: 410,
    message: '이 이벤트 수집기는 종료되었습니다.',
    service: 'hondigil-event-collector',
    schemaVersion: APP.SCHEMA_VERSION,
    serverTime: new Date().toISOString()
  });
}

/**
 * 폐기된 JSON 수집기의 요청을 모두 거부합니다.
 *
 * Apps Script ContentService는 임의 HTTP 상태 코드를 지정할 수 없으므로 실제
 * 응답은 200일 수 있습니다. 호출자는 JSON의 ok=false, code, status=410을
 * 확인해야 합니다. 운영 배포 자체를 중지하고 URL·토큰을 폐기하는 것이 우선입니다.
 */
function doPost(e) {
  try {
    const payload = parseJsonBody_(e);

    if (!APP.LEGACY_EVENT_INGEST_ENABLED) {
      throw apiError_(
        'COLLECTOR_RETIRED',
        '이 이벤트 수집기는 종료되었습니다.',
        410
      );
    }

    if (payload.action === 'admin-login') {
      return handleAdminLogin_(payload);
    }

    requireEventIngestToken_(payload.ingestToken);
    const event = validateAndNormalizeEvent_(payload);
    const anonymousToken = authorizeAnonymousId_(event, payload.anonymousToken);
    event.payloadHash = eventPayloadHash_(event);
    const writeResult = appendEventSafely_(event);

    const response = {
      ok: true,
      accepted: true,
      duplicate: writeResult.duplicate,
      requestId: event.requestId,
      anonymousId: event.anonymousId,
      anonymousIdGenerated: event.anonymousIdGenerated,
      serverTime: new Date().toISOString()
    };
    if (event.anonymousIdGenerated) {
      response.anonymousToken = anonymousToken;
    }
    return jsonResponse_(response);
  } catch (error) {
    // 사용자 데이터나 비밀번호를 로그에 남기지 않습니다.
    console.error('[hondigil] ' + (error.code || 'INTERNAL_ERROR') + ': ' + error.message);
    return jsonResponse_({
      ok: false,
      accepted: false,
      code: error.code || 'INTERNAL_ERROR',
      message: error.publicMessage || '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.',
      status: error.status || 500,
      serverTime: new Date().toISOString()
    });
  }
}

/**
 * 최초 1회 실행해 Events 시트와 헤더를 준비합니다.
 * 이미 데이터가 있으면 삭제하거나 덮어쓰지 않습니다.
 */
function setupSheets() {
  const spreadsheet = getSpreadsheet_();
  // 웹 앱 실행에는 "활성 스프레드시트" 문맥이 없을 수 있으므로,
  // 최초 설정 때 대상 ID를 Script Properties에 고정해 둡니다.
  PropertiesService.getScriptProperties().setProperty(
    PROPERTY_KEYS.SPREADSHEET_ID,
    spreadsheet.getId()
  );
  spreadsheet.setSpreadsheetTimeZone(APP.TIME_ZONE);
  spreadsheet.setSpreadsheetLocale(APP.LOCALE);

  const sheet = ensureEventsSheet_(spreadsheet);
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, 1, APP.HEADERS.length)
    .setFontWeight('bold')
    .setBackground('#E8F2ED')
    .setFontColor('#173E2F');
  sheet.getRange('A:B').setNumberFormat('yyyy-mm-dd hh:mm:ss');
  sheet.autoResizeColumns(1, APP.HEADERS.length);

  console.log('혼디길 Events 시트 준비 완료: ' + spreadsheet.getUrl());
  return {
    ok: true,
    spreadsheetUrl: spreadsheet.getUrl(),
    sheetName: APP.SHEET_NAME,
    columns: APP.HEADERS.slice()
  };
}

/**
 * 관리자 데모 로그인용 비밀번호를 Script Properties에 해시로 저장합니다.
 *
 * Apps Script 편집기에서 매개변수 없이 실행할 때:
 * 1) 프로젝트 설정 > 스크립트 속성에 ADMIN_PASSWORD_SETUP_VALUE를 추가
 * 2) 이 함수를 한 번 실행
 * 3) 평문 설정값은 자동 삭제됨
 *
 * 운영 환경에서는 별도의 인증 서비스로 교체해야 합니다.
 */
function setAdminPassword(password) {
  const properties = PropertiesService.getScriptProperties();
  const candidate = String(
    password || properties.getProperty(PROPERTY_KEYS.ADMIN_PASSWORD_SETUP_VALUE) || ''
  );

  if (candidate.length < 10 || candidate.length > 128) {
    throw new Error('관리자 비밀번호는 10자 이상 128자 이하로 설정해 주세요.');
  }

  const salt = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  properties.setProperties({
    [PROPERTY_KEYS.ADMIN_PASSWORD_SALT]: salt,
    [PROPERTY_KEYS.ADMIN_PASSWORD_HASH]: sha256_(salt + ':' + candidate),
    [PROPERTY_KEYS.ADMIN_LOGIN_ENABLED]: 'true'
  });
  properties.deleteProperty(PROPERTY_KEYS.ADMIN_PASSWORD_SETUP_VALUE);

  console.log('관리자 데모 비밀번호를 해시로 저장했습니다. 평문 설정값은 삭제되었습니다.');
  return { ok: true };
}

/** 관리자 데모 로그인을 끄고 저장된 비밀번호 해시를 삭제합니다. */
function clearAdminPassword() {
  const properties = PropertiesService.getScriptProperties();
  properties.deleteProperty(PROPERTY_KEYS.ADMIN_PASSWORD_SALT);
  properties.deleteProperty(PROPERTY_KEYS.ADMIN_PASSWORD_HASH);
  properties.setProperty(PROPERTY_KEYS.ADMIN_LOGIN_ENABLED, 'false');
  return { ok: true };
}

/**
 * 서버 간 이벤트 수집 토큰을 설정합니다. 브라우저 JavaScript에는 넣지 마세요.
 * Apps Script 편집기에서 매개변수 없이 실행할 때는 스크립트 속성의
 * EVENT_INGEST_TOKEN_SETUP_VALUE를 읽고 평문 설정값을 즉시 삭제합니다.
 */
function setEventIngestToken(token) {
  const properties = PropertiesService.getScriptProperties();
  const candidate = String(
    token || properties.getProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_SETUP_VALUE) || ''
  );
  if (candidate.length < 32 || candidate.length > 256) {
    throw new Error('이벤트 수집 토큰은 32자 이상 256자 이하로 설정해 주세요.');
  }

  const salt = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  properties.setProperties({
    [PROPERTY_KEYS.EVENT_INGEST_TOKEN_SALT]: salt,
    [PROPERTY_KEYS.EVENT_INGEST_TOKEN_HASH]: sha256_(salt + ':' + candidate),
    [PROPERTY_KEYS.EVENT_INGEST_ENABLED]: 'true'
  });
  properties.deleteProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_SETUP_VALUE);
  ensureAnonymousSigningSecret_();
  return { ok: true };
}

/** 이벤트 수집을 즉시 비활성화하고 저장된 토큰 해시를 삭제합니다. */
function clearEventIngestToken() {
  const properties = PropertiesService.getScriptProperties();
  properties.deleteProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_SALT);
  properties.deleteProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_HASH);
  properties.setProperty(PROPERTY_KEYS.EVENT_INGEST_ENABLED, 'false');
  return { ok: true };
}

function requireEventIngestToken_(candidate) {
  const properties = PropertiesService.getScriptProperties();
  const enabled = properties.getProperty(PROPERTY_KEYS.EVENT_INGEST_ENABLED) === 'true';
  const salt = properties.getProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_SALT) || '';
  const expected = properties.getProperty(PROPERTY_KEYS.EVENT_INGEST_TOKEN_HASH) || '';
  const value = typeof candidate === 'string' ? candidate : '';
  const actual = salt && value.length <= 256 ? sha256_(salt + ':' + value) : '';
  if (!enabled || !expected || !constantTimeEquals_(actual, expected)) {
    throw apiError_('EVENT_INGEST_FORBIDDEN', '이벤트 수집 권한을 확인할 수 없습니다.', 403);
  }
}

function ensureAnonymousSigningSecret_() {
  const properties = PropertiesService.getScriptProperties();
  let secret = properties.getProperty(PROPERTY_KEYS.ANONYMOUS_SIGNING_SECRET) || '';
  if (!secret) {
    secret = Utilities.getUuid().replace(/-/g, '') +
      Utilities.getUuid().replace(/-/g, '') +
      Utilities.getUuid().replace(/-/g, '');
    properties.setProperty(PROPERTY_KEYS.ANONYMOUS_SIGNING_SECRET, secret);
  }
  return secret;
}

function signAnonymousId_(anonymousId) {
  return hmacSha256_(anonymousId, ensureAnonymousSigningSecret_());
}

function authorizeAnonymousId_(event, candidateToken) {
  const expected = signAnonymousId_(event.anonymousId);
  if (!event.anonymousIdGenerated && !constantTimeEquals_(String(candidateToken || ''), expected)) {
    throw apiError_('ANONYMOUS_OWNER_FORBIDDEN', '익명 사용자 소유권을 확인할 수 없습니다.', 403);
  }
  return expected;
}

function handleAdminLogin_(payload) {
  const properties = PropertiesService.getScriptProperties();
  const enabled = properties.getProperty(PROPERTY_KEYS.ADMIN_LOGIN_ENABLED) === 'true';

  if (!enabled) {
    throw apiError_(
      'ADMIN_LOGIN_DISABLED',
      '관리자 데모 로그인이 비활성화되어 있습니다.',
      403
    );
  }

  const password = typeof payload.password === 'string' ? payload.password : '';
  if (!verifyAdminPassword_(password)) {
    // 계정 존재 여부나 해시 설정 상태를 구분해 노출하지 않습니다.
    throw apiError_('INVALID_ADMIN_CREDENTIALS', '비밀번호를 확인해 주세요.', 401);
  }

  // 이 응답은 데모용 확인일 뿐 서버 세션이나 권한 토큰을 발급하지 않습니다.
  return jsonResponse_({
    ok: true,
    authenticated: true,
    demoOnly: true,
    serverTime: new Date().toISOString()
  });
}

function verifyAdminPassword_(candidate) {
  if (typeof candidate !== 'string' || candidate.length > 128) {
    return false;
  }

  const properties = PropertiesService.getScriptProperties();
  const salt = properties.getProperty(PROPERTY_KEYS.ADMIN_PASSWORD_SALT) || '';
  const expected = properties.getProperty(PROPERTY_KEYS.ADMIN_PASSWORD_HASH) || '';
  if (!salt || !expected) {
    return false;
  }

  const actual = sha256_(salt + ':' + candidate);
  return constantTimeEquals_(actual, expected);
}

function parseJsonBody_(e) {
  const contents = e && e.postData && typeof e.postData.contents === 'string'
    ? e.postData.contents
    : '';

  if (!contents) {
    throw apiError_('EMPTY_BODY', 'JSON 요청 본문이 필요합니다.', 400);
  }
  if (Utilities.newBlob(contents).getBytes().length > APP.MAX_BODY_BYTES) {
    throw apiError_('PAYLOAD_TOO_LARGE', '요청 데이터가 너무 큽니다.', 413);
  }

  try {
    const parsed = JSON.parse(contents);
    if (!isPlainObject_(parsed)) {
      throw new Error('not an object');
    }
    return parsed;
  } catch (error) {
    throw apiError_('INVALID_JSON', '올바른 JSON 객체를 보내 주세요.', 400);
  }
}

function validateAndNormalizeEvent_(payload) {
  const eventType = cleanText_(payload.eventType, 50);
  if (APP.ALLOWED_EVENTS.indexOf(eventType) === -1) {
    throw apiError_('EVENT_NOT_ALLOWED', '허용되지 않은 이벤트입니다.', 400);
  }

  const schemaVersion = payload.schemaVersion == null
    ? APP.SCHEMA_VERSION
    : Number(payload.schemaVersion);
  if (schemaVersion !== APP.SCHEMA_VERSION) {
    throw apiError_('UNSUPPORTED_SCHEMA', '지원하지 않는 이벤트 스키마 버전입니다.', 400);
  }

  const data = payload.data == null ? {} : payload.data;
  if (!isPlainObject_(data)) {
    throw apiError_('INVALID_DATA', 'data는 JSON 객체여야 합니다.', 400);
  }

  const forbiddenPath = findForbiddenKey_(data, 'data', 0);
  if (forbiddenPath) {
    throw apiError_(
      'SENSITIVE_DATA_REJECTED',
      '비밀번호, 토큰, 사진 원본은 전송할 수 없습니다.',
      400
    );
  }

  const sanitizedData = sanitizeJsonValue_(data, 0);
  const dataJson = JSON.stringify(sanitizedData);
  if (dataJson.length > APP.MAX_DATA_JSON_CHARS) {
    throw apiError_('DATA_TOO_LARGE', '이벤트 상세 데이터가 너무 큽니다.', 413);
  }

  const requestId = normalizeRequestId_(payload.requestId);
  const anonymous = normalizeAnonymousId_(payload.anonymousId);
  const nickname = cleanText_(payload.nickname != null ? payload.nickname : data.nickname, 30);
  if (eventType === 'user_registered' && nickname.length < 2) {
    throw apiError_('NICKNAME_REQUIRED', '닉네임은 2자 이상 입력해 주세요.', 400);
  }

  const courseId = cleanText_(firstDefined_(payload.courseId, data.courseId), 80);
  const restaurantId = cleanText_(firstDefined_(payload.restaurantId, data.restaurantId), 80);
  if (APP.COURSE_EVENTS.indexOf(eventType) !== -1 && !courseId) {
    throw apiError_('COURSE_ID_REQUIRED', '코스 이벤트에는 courseId가 필요합니다.', 400);
  }
  if (APP.RESTAURANT_EVENTS.indexOf(eventType) !== -1 && !restaurantId) {
    throw apiError_(
      'RESTAURANT_ID_REQUIRED',
      '맛집 이벤트에는 restaurantId가 필요합니다.',
      400
    );
  }

  return {
    requestId: requestId,
    eventType: eventType,
    anonymousId: anonymous.value,
    anonymousIdGenerated: anonymous.generated,
    nickname: nickname,
    occurredAt: normalizeOccurredAt_(payload.occurredAt),
    courseId: courseId,
    courseName: cleanText_(firstDefined_(payload.courseName, data.courseName), 120),
    restaurantId: restaurantId,
    restaurantName: cleanText_(firstDefined_(payload.restaurantName, data.restaurantName), 120),
    result: normalizeResult_(firstDefined_(payload.result, data.result, data.success)),
    location: normalizeLocation_(firstDefined_(payload.location, data.location)),
    target: cleanText_(firstDefined_(payload.target, data.target), 120),
    destinationUrl: cleanText_(firstDefined_(payload.destinationUrl, data.destinationUrl, data.url), 500),
    page: cleanText_(firstDefined_(payload.page, data.page), 80),
    userAgent: cleanText_(firstDefined_(payload.userAgent, data.userAgent), 300),
    schemaVersion: schemaVersion,
    dataJson: dataJson
  };
}

function appendEventSafely_(event) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(APP.LOCK_TIMEOUT_MS)) {
    throw apiError_('SERVER_BUSY', '서버가 사용 중입니다. 잠시 후 다시 시도해 주세요.', 503);
  }

  try {
    const spreadsheet = getSpreadsheet_();
    const sheet = ensureEventsSheet_(spreadsheet);

    // 클라이언트 재시도 시 같은 requestId가 다시 적재되지 않게 합니다.
    const existingRequestCell = findRequestId_(sheet, event.requestId);
    if (existingRequestCell) {
      const row = existingRequestCell.getRow();
      const storedAnonymousId = sheet.getRange(row, 5).getDisplayValue();
      const payloadHashColumn = APP.HEADERS.indexOf('payload_hash') + 1;
      const storedPayloadHash = sheet.getRange(row, payloadHashColumn).getDisplayValue();
      if (storedAnonymousId !== event.anonymousId) {
        throw apiError_('ANONYMOUS_OWNER_FORBIDDEN', '다른 사용자의 요청입니다.', 403);
      }
      if (!storedPayloadHash || !constantTimeEquals_(storedPayloadHash, event.payloadHash)) {
        throw apiError_('REQUEST_ID_CONFLICT', '같은 requestId에 다른 이벤트 내용이 있습니다.', 409);
      }
      return {
        duplicate: true,
        anonymousId: event.anonymousId
      };
    }

    const receivedAt = new Date();
    sheet.appendRow([
      receivedAt,
      event.occurredAt,
      safeSheetText_(event.requestId),
      safeSheetText_(event.eventType),
      safeSheetText_(event.anonymousId),
      safeSheetText_(event.nickname),
      safeSheetText_(event.courseId),
      safeSheetText_(event.courseName),
      safeSheetText_(event.restaurantId),
      safeSheetText_(event.restaurantName),
      safeSheetText_(event.result),
      event.location ? event.location.latitude : '',
      event.location ? event.location.longitude : '',
      event.location ? event.location.accuracy : '',
      safeSheetText_(event.target),
      safeSheetText_(event.destinationUrl),
      safeSheetText_(event.page),
      safeSheetText_(event.userAgent),
      event.schemaVersion,
      event.dataJson,
      safeSheetText_(event.payloadHash)
    ]);

    return { duplicate: false, anonymousId: event.anonymousId };
  } finally {
    lock.releaseLock();
  }
}

function getSpreadsheet_() {
  const spreadsheetId = PropertiesService.getScriptProperties()
    .getProperty(PROPERTY_KEYS.SPREADSHEET_ID);

  if (spreadsheetId) {
    return SpreadsheetApp.openById(spreadsheetId);
  }

  const active = SpreadsheetApp.getActiveSpreadsheet();
  if (!active) {
    throw apiError_(
      'SPREADSHEET_NOT_CONFIGURED',
      'Apps Script의 SPREADSHEET_ID 설정이 필요합니다.',
      500
    );
  }
  return active;
}

function ensureEventsSheet_(spreadsheet) {
  let sheet = spreadsheet.getSheetByName(APP.SHEET_NAME);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(APP.SHEET_NAME);
  }

  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, APP.HEADERS.length).setValues([APP.HEADERS.slice()]);
  } else {
    const legacyHeaders = APP.HEADERS.slice(0, -1);
    const currentLegacyHeaders = sheet.getRange(1, 1, 1, legacyHeaders.length).getDisplayValues()[0];
    const payloadHashHeader = sheet.getRange(1, APP.HEADERS.length).getDisplayValue();
    if (currentLegacyHeaders.join('|') === legacyHeaders.join('|') && !payloadHashHeader) {
      sheet.getRange(1, APP.HEADERS.length).setValue('payload_hash');
    } else if (currentLegacyHeaders.join('|') !== legacyHeaders.join('|') || payloadHashHeader !== 'payload_hash') {
      throw apiError_(
        'INVALID_SHEET_HEADER',
        'Events 시트의 첫 행 열 구조를 README와 맞춰 주세요.',
        500
      );
    }
  }
  return sheet;
}

function findRequestId_(sheet, requestId) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return null;
  }
  return sheet
    .getRange(2, 3, lastRow - 1, 1)
    .createTextFinder(requestId)
    .matchEntireCell(true)
    .findNext();
}

function normalizeRequestId_(value) {
  if (value == null || value === '') {
    return 'req_' + Utilities.getUuid();
  }
  const requestId = String(value).trim();
  if (!/^[A-Za-z0-9._:-]{8,100}$/.test(requestId)) {
    throw apiError_('INVALID_REQUEST_ID', 'requestId 형식을 확인해 주세요.', 400);
  }
  return requestId;
}

function normalizeAnonymousId_(value) {
  if (value == null || value === '') {
    return { value: 'anon_' + Utilities.getUuid(), generated: true };
  }
  const anonymousId = String(value).trim();
  if (!/^[A-Za-z0-9._:-]{8,100}$/.test(anonymousId)) {
    throw apiError_('INVALID_ANONYMOUS_ID', 'anonymousId 형식을 확인해 주세요.', 400);
  }
  return { value: anonymousId, generated: false };
}

function eventPayloadHash_(event) {
  return sha256_(JSON.stringify({
    requestId: event.requestId,
    eventType: event.eventType,
    anonymousId: event.anonymousId,
    nickname: event.nickname,
    occurredAt: event.occurredAt.toISOString(),
    courseId: event.courseId,
    courseName: event.courseName,
    restaurantId: event.restaurantId,
    restaurantName: event.restaurantName,
    result: event.result,
    location: event.location,
    target: event.target,
    destinationUrl: event.destinationUrl,
    page: event.page,
    userAgent: event.userAgent,
    schemaVersion: event.schemaVersion,
    dataJson: event.dataJson
  }));
}

function normalizeOccurredAt_(value) {
  if (value == null || value === '') {
    return new Date();
  }
  const parsed = new Date(value);
  const now = Date.now();
  const oneYearAgo = now - 366 * 24 * 60 * 60 * 1000;
  const tenMinutesLater = now + 10 * 60 * 1000;
  if (isNaN(parsed.getTime()) || parsed.getTime() < oneYearAgo || parsed.getTime() > tenMinutesLater) {
    throw apiError_('INVALID_OCCURRED_AT', 'occurredAt 시각을 확인해 주세요.', 400);
  }
  return parsed;
}

function normalizeLocation_(value) {
  if (value == null || value === '') {
    return null;
  }
  if (!isPlainObject_(value)) {
    throw apiError_('INVALID_LOCATION', 'location 형식을 확인해 주세요.', 400);
  }

  const latitude = Number(firstDefined_(value.latitude, value.lat));
  const longitude = Number(firstDefined_(value.longitude, value.lng, value.lon));
  const accuracyValue = firstDefined_(value.accuracy, value.accuracyM);
  const accuracy = accuracyValue == null || accuracyValue === '' ? '' : Number(accuracyValue);

  if (!isFinite(latitude) || latitude < -90 || latitude > 90 ||
      !isFinite(longitude) || longitude < -180 || longitude > 180 ||
      (accuracy !== '' && (!isFinite(accuracy) || accuracy < 0 || accuracy > 100000))) {
    throw apiError_('INVALID_LOCATION', '위도, 경도 또는 정확도 값을 확인해 주세요.', 400);
  }

  return {
    latitude: latitude,
    longitude: longitude,
    accuracy: accuracy
  };
}

function normalizeResult_(value) {
  if (value === true) return 'success';
  if (value === false) return 'failure';
  const result = cleanText_(value, 30).toLowerCase();
  if (!result) return '';
  if (['success', 'failure', 'cancelled', 'pending'].indexOf(result) === -1) {
    throw apiError_('INVALID_RESULT', 'result 값을 확인해 주세요.', 400);
  }
  return result;
}

function cleanText_(value, maxLength) {
  if (value == null) return '';
  return String(value)
    .replace(/[\u0000-\u001F\u007F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, maxLength);
}

function safeSheetText_(value) {
  const text = value == null ? '' : String(value);
  // Google Sheets 수식 주입을 막습니다.
  return /^[=+\-@]/.test(text) ? "'" + text : text;
}

function findForbiddenKey_(value, path, depth) {
  if (depth > 5 || value == null || typeof value !== 'object') {
    return '';
  }
  const keys = Object.keys(value);
  for (let i = 0; i < keys.length; i += 1) {
    const key = keys[i];
    const normalizedKey = String(key).toLowerCase().replace(/[^a-z0-9]/g, '');
    const forbiddenFragments = [
      'password',
      'passwd',
      'secret',
      'token',
      'authorization',
      'cookie',
      'photodata',
      'photobase64',
      'imagedata',
      'imagebase64'
    ];
    if (forbiddenFragments.some(function (fragment) {
      return normalizedKey.indexOf(fragment) !== -1;
    })) {
      return path + '.' + key;
    }
    const nested = findForbiddenKey_(value[key], path + '.' + key, depth + 1);
    if (nested) return nested;
  }
  return '';
}

function sanitizeJsonValue_(value, depth) {
  if (depth > 5 || value == null) return null;
  if (typeof value === 'string') return cleanText_(value, 500);
  if (typeof value === 'number') return isFinite(value) ? value : null;
  if (typeof value === 'boolean') return value;
  if (Array.isArray(value)) {
    return value.slice(0, 30).map(function (item) {
      return sanitizeJsonValue_(item, depth + 1);
    });
  }
  if (isPlainObject_(value)) {
    const result = {};
    Object.keys(value).slice(0, 50).forEach(function (key) {
      result[cleanText_(key, 80)] = sanitizeJsonValue_(value[key], depth + 1);
    });
    return result;
  }
  return null;
}

function sha256_(value) {
  const bytes = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256,
    value,
    Utilities.Charset.UTF_8
  );
  return Utilities.base64EncodeWebSafe(bytes).replace(/=+$/g, '');
}

function hmacSha256_(value, secret) {
  const bytes = Utilities.computeHmacSha256Signature(
    value,
    secret,
    Utilities.Charset.UTF_8
  );
  return Utilities.base64EncodeWebSafe(bytes).replace(/=+$/g, '');
}

function constantTimeEquals_(left, right) {
  if (typeof left !== 'string' || typeof right !== 'string' || left.length !== right.length) {
    return false;
  }
  let difference = 0;
  for (let i = 0; i < left.length; i += 1) {
    difference |= left.charCodeAt(i) ^ right.charCodeAt(i);
  }
  return difference === 0;
}

function firstDefined_() {
  for (let i = 0; i < arguments.length; i += 1) {
    if (arguments[i] !== undefined && arguments[i] !== null) {
      return arguments[i];
    }
  }
  return undefined;
}

function isPlainObject_(value) {
  return Object.prototype.toString.call(value) === '[object Object]';
}

function apiError_(code, publicMessage, status) {
  const error = new Error(publicMessage);
  error.code = code;
  error.publicMessage = publicMessage;
  error.status = status;
  return error;
}

function jsonResponse_(body) {
  return ContentService
    .createTextOutput(JSON.stringify(body))
    .setMimeType(ContentService.MimeType.JSON);
}
