import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const ANALYTICS_SOURCE_URL = new URL('../static/assets/js/core/analytics.js', import.meta.url);
const CONSENT_KEY = 'hondigil_analytics_consent_v1';
const QUEUE_KEY = 'hondigil_analytics_queue_v1';
const STATS_KEY = 'hondigil_analytics_delivery_v1';
const REPORT_KEY = 'hondigil_analytics_report_v1';
const SESSION_KEY = 'hondigil_analytics_session_v1';
const VISIT_KEY = 'hondigil_analytics_visit_v1';
const EPOCH_KEY = 'hondigil_analytics_consent_epoch_v1';
const CONSENT_VERSION = '2026-07-21';
const GRANTED = `granted:${CONSENT_VERSION}`;
const EPOCH_A = '11111111-1111-4111-8111-111111111111';
const EPOCH_B = '22222222-2222-4222-8222-222222222222';

let importSequence = 0;

class MemoryStorage {
  #values = new Map();

  constructor(initial = {}) {
    for (const [key, value] of Object.entries(initial)) this.setItem(key, value);
  }

  get length() {
    return this.#values.size;
  }

  clear() {
    this.#values.clear();
  }

  getItem(key) {
    key = String(key);
    return this.#values.has(key) ? this.#values.get(key) : null;
  }

  key(index) {
    return [...this.#values.keys()][index] ?? null;
  }

  removeItem(key) {
    this.#values.delete(String(key));
  }

  setItem(key, value) {
    this.#values.set(String(key), String(value));
  }

  keys() {
    return [...this.#values.keys()];
  }
}

class BrowserHarness {
  constructor({localStorage = new MemoryStorage(), sessionStorage = new MemoryStorage()} = {}) {
    this.localStorage = localStorage;
    this.sessionStorage = sessionStorage;
    this.clock = Date.now();
    this.fetchCalls = [];
    this.fetchHandler = async (url) => {
      throw new Error(`Unexpected fetch: ${url}`);
    };
    this.timers = new Map();
    this.nextTimerId = 1;
    this.uuidSequence = 1;
    this.savedGlobals = new Map();
    this.originalMathRandom = Math.random;
  }

  install() {
    const defineGlobal = (name, value) => {
      this.savedGlobals.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
      Object.defineProperty(globalThis, name, {configurable: true, writable: true, value});
    };

    const windowListeners = new Map();
    const documentListeners = new Map();
    const window = {
      crypto: {
        randomUUID: () => {
          const suffix = String(this.uuidSequence++).padStart(12, '0');
          return `00000000-0000-4000-8000-${suffix}`;
        },
      },
      addEventListener: (type, listener) => windowListeners.set(type, listener),
      clearTimeout: (id) => this.timers.delete(id),
      setTimeout: (callback, delay = 0) => {
        const id = this.nextTimerId++;
        this.timers.set(id, {callback, delay: Number(delay)});
        return id;
      },
    };
    window.window = window;

    const document = {
      visibilityState: 'visible',
      addEventListener: (type, listener) => documentListeners.set(type, listener),
      querySelector: (selector) => selector === 'meta[name="hondigil-api-base"]'
        ? {content: 'https://api.test/api/v1'}
        : null,
    };
    const location = {
      hostname: 'app.test',
      origin: 'https://app.test',
      port: '',
      protocol: 'https:',
    };
    const navigator = {onLine: true};
    const NativeDate = globalThis.Date;
    const harness = this;
    class HarnessDate extends NativeDate {
      constructor(...args) {
        if (args.length) super(...args);
        else super(harness.clock);
      }

      static now() {
        return harness.clock;
      }
    }

    defineGlobal('window', window);
    defineGlobal('document', document);
    defineGlobal('location', location);
    defineGlobal('navigator', navigator);
    defineGlobal('localStorage', this.localStorage);
    defineGlobal('sessionStorage', this.sessionStorage);
    defineGlobal('Date', HarnessDate);
    defineGlobal('fetch', async (url, options = {}) => {
      const call = {url: String(url), options};
      this.fetchCalls.push(call);
      return this.fetchHandler(call.url, options, call);
    });
    Math.random = () => 0.5;
    return this;
  }

  cleanup() {
    Math.random = this.originalMathRandom;
    for (const [name, descriptor] of this.savedGlobals) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  }

  activeTimers() {
    return [...this.timers.values()];
  }

  advance(milliseconds) {
    this.clock += milliseconds;
  }
}

async function importAnalytics() {
  const source = await readFile(ANALYTICS_SOURCE_URL, 'utf8');
  const encoded = Buffer.from(source).toString('base64');
  importSequence += 1;
  return import(`data:text/javascript;base64,${encoded}#test-${importSequence}`);
}

function jsonResponse(status, body, extraHeaders = {}) {
  const headers = new Headers({'content-type': 'application/json', ...extraHeaders});
  return {
    ok: status >= 200 && status < 300,
    status,
    headers,
    async json() {
      return body;
    },
  };
}

function acceptedBatch(options, status = 'accepted') {
  const payload = JSON.parse(options.body);
  return jsonResponse(200, {
    results: payload.events.map((event) => ({requestId: event.requestId, status})),
  });
}

function seoulVisitMarker(milliseconds) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date(milliseconds));
  const value = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return `${CONSENT_VERSION}:${value.year}-${value.month}-${value.day}`;
}

function seedConsentedTab(harness, sessionId = 'ses_test_tab') {
  harness.localStorage.setItem(CONSENT_KEY, GRANTED);
  harness.localStorage.setItem(EPOCH_KEY, EPOCH_A);
  harness.sessionStorage.setItem(SESSION_KEY, sessionId);
  harness.sessionStorage.setItem(VISIT_KEY, seoulVisitMarker(harness.clock));
}

function queueFor(harness) {
  return JSON.parse(harness.localStorage.getItem(QUEUE_KEY) || '[]');
}

function statsFor(harness) {
  return JSON.parse(harness.localStorage.getItem(STATS_KEY) || '{}');
}

function installReadyCollectorFetch(harness, onBatch) {
  harness.fetchHandler = async (url, options) => {
    if (url.endsWith('/bootstrap/')) {
      return jsonResponse(200, {
        analyticsAuthenticated: true,
        csrfToken: 'csrf-test-token',
        analyticsConsentEpoch: EPOCH_A,
      });
    }
    if (url.endsWith('/events/batch/')) return onBatch(url, options);
    throw new Error(`Unexpected fetch: ${url}`);
  };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return {promise, reject, resolve};
}

async function waitUntil(predicate, message) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (predicate()) return;
    await new Promise((resolve) => setImmediate(resolve));
  }
  assert.fail(message);
}

test('does not collect or create identifiers before explicit consent', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();

  assert.equal(analytics.hasAnalyticsConsent(), false);
  assert.equal(analytics.track('page_viewed', {page: 'home'}), false);
  assert.equal(harness.localStorage.length, 0);
  assert.equal(harness.sessionStorage.length, 0);
  assert.equal(harness.fetchCalls.length, 0);
});

test('records an analytics visit once per Asia/Seoul calendar day', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  harness.clock = Date.UTC(2026, 6, 21, 14, 59, 0); // 2026-07-21 23:59 in Seoul.
  harness.localStorage.setItem(CONSENT_KEY, GRANTED);
  harness.localStorage.setItem(EPOCH_KEY, EPOCH_A);
  harness.sessionStorage.setItem(SESSION_KEY, 'ses_daily_visit');
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const sessionCalls = [];

  harness.fetchHandler = async (url, options) => {
    if (url.endsWith('/bootstrap/')) {
      return jsonResponse(200, {
        analyticsAuthenticated: true,
        csrfToken: 'csrf-test-token',
        analyticsConsentEpoch: EPOCH_A,
      });
    }
    if (url.endsWith('/analytics/session/')) {
      sessionCalls.push({url, method: options.method, body: options.body});
      return jsonResponse(200, {consentEpoch: EPOCH_A});
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(sessionCalls.length, 1);
  assert.equal(harness.sessionStorage.getItem(VISIT_KEY), `${CONSENT_VERSION}:2026-07-21`);

  harness.advance(30_000);
  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(sessionCalls.length, 1, 'same Seoul day must not record a second visit');

  harness.advance(90_000); // 2026-07-22 00:01 in Seoul, still 2026-07-21 UTC.
  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(sessionCalls.length, 2, 'the next Seoul day must record a new visit');
  assert.equal(harness.sessionStorage.getItem(VISIT_KEY), `${CONSENT_VERSION}:2026-07-22`);
  assert.ok(sessionCalls.every((call) => call.method === 'POST' && call.body === '{}'));
});

test('emits only allowlisted journey and coarse geolocation fields', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();

  const journeyId = analytics.createAnalyticsJourneyId();
  assert.match(journeyId, /^jny_[A-Za-z0-9._:-]{1,100}$/);
  assert.equal(analytics.track('geolocation_result', {
    courseId: 'course_123',
    result: 'success',
    accuracyBucket: '25_to_50m',
    nickname: 'should-not-leave-device',
    latitude: 33.499,
    longitude: 126.531,
    accuracy: 12.3,
    arbitrary: {gps: true},
  }, {activityId: 'act_123', journeyId}), true);
  assert.equal(analytics.track('geolocation_result', {
    courseId: 'course_123',
    result: 'permission_denied',
    accuracyBucket: 'under_25m',
    latitude: 33.4,
  }, {journeyId: 'invalid journey id'}), true);
  assert.equal(analytics.track('geolocation_result', {
    courseId: 'course_123',
    result: 'success',
    accuracyBucket: '12.3m',
  }), false);
  assert.equal(analytics.track('geolocation_result', {
    courseId: 'course_123',
    result: 'precise_coordinate',
  }), false);

  const queue = queueFor(harness);
  assert.equal(queue.length, 2);
  assert.deepEqual(queue[0].data, {
    courseId: 'course_123',
    result: 'success',
    accuracyBucket: '25_to_50m',
  });
  assert.equal(queue[0].consentEpoch, EPOCH_A);
  assert.equal(queue[0].activityId, 'act_123');
  assert.equal(queue[0].journeyId, journeyId);
  assert.deepEqual(queue[1].data, {courseId: 'course_123', result: 'permission_denied'});
  assert.equal('journeyId' in queue[1], false);

  const forbiddenKeys = new Set(['nickname', 'latitude', 'longitude', 'accuracy', 'coordinates', 'coords']);
  const inspect = (value) => {
    if (!value || typeof value !== 'object') return;
    for (const [key, child] of Object.entries(value)) {
      assert.equal(forbiddenKeys.has(key), false, `forbidden field leaked: ${key}`);
      inspect(child);
    }
  };
  inspect(queue);
});

test('reuses the exact delivery report body and requestId after response loss', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const reportBodies = [];

  installReadyCollectorFetch(harness, async (_url, options) => {
    const payload = JSON.parse(options.body);
    if (payload.events[0].eventType !== 'analytics_delivery_report') return acceptedBatch(options);
    reportBodies.push(options.body);
    if (reportBodies.length === 1) throw new Error('response lost after server receipt');
    return acceptedBatch(options, 'duplicate');
  });

  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(analytics.track('page_viewed', {page: 'home'}), true);
  assert.equal(await analytics.flush(), false);
  assert.equal(queueFor(harness).length, 0);
  assert.ok(harness.localStorage.getItem(REPORT_KEY));

  harness.advance(10_000);
  assert.equal(await analytics.flush(), true);
  assert.equal(reportBodies.length, 2);
  assert.equal(reportBodies[1], reportBodies[0]);
  const firstRequestId = JSON.parse(reportBodies[0]).events[0].requestId;
  const retryRequestId = JSON.parse(reportBodies[1]).events[0].requestId;
  assert.equal(JSON.parse(reportBodies[0]).events[0].consentEpoch, EPOCH_A);
  assert.equal(retryRequestId, firstRequestId);
  assert.equal(harness.localStorage.getItem(REPORT_KEY), null);
});

test('preserves events tracked while a delivery report is in flight', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  let pendingReport;

  installReadyCollectorFetch(harness, async (_url, options) => {
    const payload = JSON.parse(options.body);
    if (payload.events[0].eventType !== 'analytics_delivery_report') return acceptedBatch(options);
    pendingReport = deferred();
    return pendingReport.promise;
  });

  assert.equal(await analytics.initAnalytics(), true);
  analytics.track('page_viewed', {page: 'home'});
  const flushing = analytics.flush();
  await waitUntil(() => pendingReport, 'delivery report request did not start');

  assert.equal(analytics.track('page_viewed', {page: 'courses'}), true);
  const duringFlight = statsFor(harness);
  assert.deepEqual(duringFlight, {
    generatedCount: 2,
    acknowledgedCount: 1,
    rejectedCount: 0,
    droppedCount: 0,
  });
  pendingReport.resolve(jsonResponse(200, {
    results: [{
      requestId: JSON.parse(
        harness.fetchCalls.findLast((call) => JSON.parse(call.options.body || '{"events":[]}').events?.[0]?.eventType === 'analytics_delivery_report').options.body,
      ).events[0].requestId,
      status: 'accepted',
    }],
  }));

  assert.equal(await flushing, true);
  const queue = queueFor(harness);
  assert.equal(queue.length, 1);
  assert.equal(queue[0].data.page, 'courses');
  assert.deepEqual(statsFor(harness), {
    generatedCount: 1,
    acknowledgedCount: 0,
    rejectedCount: 0,
    droppedCount: 0,
  });
  assert.equal(
    statsFor(harness).generatedCount,
    statsFor(harness).acknowledgedCount
      + statsFor(harness).rejectedCount
      + statsFor(harness).droppedCount
      + queue.length,
  );
});

test('backs off when only a pending delivery report remains', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const reportBodies = [];

  installReadyCollectorFetch(harness, async (_url, options) => {
    const payload = JSON.parse(options.body);
    if (payload.events[0].eventType !== 'analytics_delivery_report') return acceptedBatch(options);
    reportBodies.push(options.body);
    return jsonResponse(503, {detail: 'temporarily unavailable'});
  });

  assert.equal(await analytics.initAnalytics(), true);
  analytics.track('page_viewed', {page: 'home'});
  assert.equal(await analytics.flush(), false);
  assert.equal(queueFor(harness).length, 0);
  assert.ok(harness.localStorage.getItem(REPORT_KEY));
  assert.deepEqual(harness.activeTimers().map((timer) => timer.delay), [2_000]);

  harness.advance(3_000);
  assert.equal(await analytics.flush(), false);
  assert.equal(reportBodies.length, 2);
  assert.equal(reportBodies[1], reportBodies[0]);
  assert.equal(queueFor(harness).length, 0);
  assert.ok(harness.localStorage.getItem(REPORT_KEY));
  assert.deepEqual(harness.activeTimers().map((timer) => timer.delay), [4_000]);
});

test('splits delivery counters above 10,000 into valid reports without loss', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  harness.localStorage.setItem(STATS_KEY, JSON.stringify({
    generatedCount: 22_344,
    acknowledgedCount: 12_345,
    rejectedCount: 6_789,
    droppedCount: 3_210,
  }));
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const reports = [];

  installReadyCollectorFetch(harness, async (_url, options) => {
    const payload = JSON.parse(options.body);
    assert.equal(payload.events.length, 1);
    assert.equal(payload.events[0].eventType, 'analytics_delivery_report');
    reports.push(payload.events[0]);
    return acceptedBatch(options);
  });

  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(await analytics.flush(), true);
  assert.equal(await analytics.flush(), true);
  assert.equal(await analytics.flush(), true);
  assert.equal(reports.length, 3);

  for (const report of reports) {
    const data = report.data;
    for (const field of [
      'generatedCount', 'acknowledgedCount', 'rejectedCount', 'droppedCount', 'queueDepth',
    ]) {
      assert.equal(Number.isInteger(data[field]), true, `${field} must be an integer`);
      assert.ok(data[field] >= 0 && data[field] <= 10_000, `${field} must be server-valid`);
    }
    assert.equal(
      data.generatedCount,
      data.acknowledgedCount + data.rejectedCount + data.droppedCount + data.queueDepth,
    );
  }

  assert.deepEqual(reports.reduce((total, report) => ({
    acknowledgedCount: total.acknowledgedCount + report.data.acknowledgedCount,
    rejectedCount: total.rejectedCount + report.data.rejectedCount,
    droppedCount: total.droppedCount + report.data.droppedCount,
  }), {acknowledgedCount: 0, rejectedCount: 0, droppedCount: 0}), {
    acknowledgedCount: 12_345,
    rejectedCount: 6_789,
    droppedCount: 3_210,
  });
  assert.deepEqual(statsFor(harness), {
    generatedCount: 0,
    acknowledgedCount: 0,
    rejectedCount: 0,
    droppedCount: 0,
  });
});

test('withdrawal aborts ingestion, remains pending on DELETE failure, then retries', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  let ingestStarted = false;
  let ingestAborted = false;
  let deleteAttempts = 0;
  const deleteCalls = [];

  harness.fetchHandler = async (url, options) => {
    if (url.endsWith('/bootstrap/')) {
      return jsonResponse(200, {
        analyticsAuthenticated: true,
        csrfToken: 'csrf-test-token',
        analyticsConsentEpoch: EPOCH_A,
      });
    }
    if (url.endsWith('/events/batch/')) {
      ingestStarted = true;
      return new Promise((_resolve, reject) => {
        options.signal.addEventListener('abort', () => {
          ingestAborted = true;
          reject(new Error('ingestion aborted'));
        }, {once: true});
      });
    }
    if (url.includes('/me/analytics/?withdraw=1')) {
      deleteCalls.push({url, method: options.method});
      deleteAttempts += 1;
      if (deleteAttempts === 1) throw new Error('DELETE response unavailable');
      return jsonResponse(200, {ok: true});
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  assert.equal(await analytics.initAnalytics(), true);
  analytics.track('page_viewed', {page: 'home'});
  const flushing = analytics.flush();
  await waitUntil(() => ingestStarted, 'event ingestion did not start');

  const firstWithdrawal = await analytics.withdrawAnalyticsConsent();
  assert.equal((await flushing), false);
  assert.equal(ingestAborted, true);
  assert.deepEqual(firstWithdrawal, {enabled: false, deleted: false, ready: false});
  assert.equal(analytics.hasPendingAnalyticsWithdrawal(), true);
  assert.equal(harness.localStorage.getItem(CONSENT_KEY), `withdrawal-pending:${CONSENT_VERSION}`);
  assert.equal(queueFor(harness).length, 0);
  assert.ok(harness.activeTimers().some((timer) => timer.delay === 5_000));

  const retry = await analytics.withdrawAnalyticsConsent();
  assert.deepEqual(retry, {enabled: false, deleted: true, ready: false});
  assert.equal(analytics.hasPendingAnalyticsWithdrawal(), false);
  assert.equal(harness.localStorage.getItem(CONSENT_KEY), `denied:${CONSENT_VERSION}`);
  assert.equal(deleteAttempts, 2);
  assert.deepEqual(deleteCalls.map((call) => call.method), ['DELETE', 'DELETE']);
  assert.ok(deleteCalls.every((call) => call.url.endsWith('/me/analytics/?withdraw=1')));
});

test('flushes an offline event from the stable queue after a new tab session starts', {concurrency: false}, async () => {
  const sharedLocalStorage = new MemoryStorage({
    [CONSENT_KEY]: GRANTED,
    [EPOCH_KEY]: EPOCH_A,
  });

  const firstHarness = new BrowserHarness({
    localStorage: sharedLocalStorage,
    sessionStorage: new MemoryStorage({[SESSION_KEY]: 'ses_tab_a'}),
  }).install();
  globalThis.navigator.onLine = false;
  const firstAnalytics = await importAnalytics();
  assert.equal(firstAnalytics.track('page_viewed', {page: 'home'}), true);
  assert.equal(firstHarness.fetchCalls.length, 0);
  assert.equal(queueFor(firstHarness)[0].sessionId, 'ses_tab_a');
  firstHarness.cleanup();

  const secondHarness = new BrowserHarness({
    localStorage: sharedLocalStorage,
    sessionStorage: new MemoryStorage({[SESSION_KEY]: 'ses_tab_b'}),
  }).install();
  try {
    secondHarness.sessionStorage.setItem(VISIT_KEY, seoulVisitMarker(secondHarness.clock));
    const batchPayloads = [];
    installReadyCollectorFetch(secondHarness, async (_url, options) => {
      const payload = JSON.parse(options.body);
      batchPayloads.push(payload);
      return acceptedBatch(options);
    });
    const secondAnalytics = await importAnalytics();
    assert.equal(await secondAnalytics.initAnalytics(), true);
    assert.equal(await secondAnalytics.flush(), true);

    assert.equal(batchPayloads[0].events[0].eventType, 'page_viewed');
    assert.equal(batchPayloads[0].events[0].sessionId, 'ses_tab_a');
    assert.equal(batchPayloads[1].events[0].eventType, 'analytics_delivery_report');
    assert.equal(batchPayloads[1].events[0].sessionId, 'ses_tab_b');
    assert.equal(queueFor(secondHarness).length, 0);
  } finally {
    secondHarness.cleanup();
  }

  const queueKeys = sharedLocalStorage.keys()
    .filter((key) => key === QUEUE_KEY || key.startsWith(`${QUEUE_KEY}:`))
    .sort();
  assert.deepEqual(queueKeys, [QUEUE_KEY]);
});

test('rotates consent epoch without restoring an old queue or delayed response', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const oldIngestion = deferred();
  const batchPayloads = [];
  let bootstrapCount = 0;
  let oldRequestId = '';

  harness.fetchHandler = async (url, options) => {
    if (url.endsWith('/bootstrap/')) {
      bootstrapCount += 1;
      return jsonResponse(200, {
        analyticsAuthenticated: true,
        csrfToken: 'csrf-test-token',
        analyticsConsentEpoch: bootstrapCount >= 3 ? EPOCH_B : EPOCH_A,
      });
    }
    if (url.endsWith('/me/analytics/') && options.method === 'DELETE') {
      return jsonResponse(200, {ok: true, consentEpoch: EPOCH_B});
    }
    if (url.endsWith('/events/batch/')) {
      const payload = JSON.parse(options.body);
      batchPayloads.push(payload);
      const event = payload.events[0];
      if (event.eventType !== 'analytics_delivery_report' && event.consentEpoch === EPOCH_A) {
        oldRequestId = event.requestId;
        // Deliberately ignore AbortSignal to model a response already committed by the server.
        return oldIngestion.promise;
      }
      return acceptedBatch(options);
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(analytics.track('page_viewed', {page: 'home'}), true);
  const staleFlush = analytics.flush();
  await waitUntil(() => oldRequestId, 'old-epoch ingestion did not start');

  assert.deepEqual(await analytics.deleteAnalyticsData(), {deleted: true});
  await waitUntil(
    () => harness.localStorage.getItem(EPOCH_KEY) === EPOCH_B,
    'collector did not install the rotated consent epoch',
  );
  assert.equal(queueFor(harness).length, 0, 'delete-only rotation must clear the old queue');

  assert.equal(analytics.track('page_viewed', {page: 'courses'}), true);
  const newEvent = queueFor(harness)[0];
  assert.equal(newEvent.consentEpoch, EPOCH_B);
  assert.notEqual(newEvent.requestId, oldRequestId);

  oldIngestion.resolve(jsonResponse(200, {
    results: [{requestId: oldRequestId, status: 'accepted'}],
  }));
  assert.equal(await staleFlush, false);

  const queueAfterStaleResponse = queueFor(harness);
  assert.equal(queueAfterStaleResponse.length, 1);
  assert.equal(queueAfterStaleResponse[0].requestId, newEvent.requestId);
  assert.equal(queueAfterStaleResponse[0].consentEpoch, EPOCH_B);
  assert.equal(queueAfterStaleResponse.some((event) => event.requestId === oldRequestId), false);

  assert.equal(await analytics.flush(), true);
  assert.equal(queueFor(harness).length, 0);

  const postRotationPayloads = batchPayloads.slice(1);
  assert.ok(postRotationPayloads.length >= 1);
  assert.ok(postRotationPayloads
    .flatMap((payload) => payload.events)
    .every((event) => event.consentEpoch === EPOCH_B));
  const epochBReport = postRotationPayloads
    .flatMap((payload) => payload.events)
    .find((event) => event.eventType === 'analytics_delivery_report');
  assert.ok(epochBReport, 'new epoch must emit its own delivery report');
  assert.deepEqual(epochBReport.data, {
    acknowledgedCount: 1,
    rejectedCount: 0,
    droppedCount: 0,
    queueDepth: 0,
    generatedCount: 1,
  });
});

test('ignores delayed delivery-report accounting from the previous consent epoch', {concurrency: false}, async (t) => {
  const harness = new BrowserHarness().install();
  seedConsentedTab(harness);
  t.after(() => harness.cleanup());
  const analytics = await importAnalytics();
  const oldReportResponse = deferred();
  const reports = [];
  let bootstrapCount = 0;
  let oldReportRequestId = '';

  harness.fetchHandler = async (url, options) => {
    if (url.endsWith('/bootstrap/')) {
      bootstrapCount += 1;
      return jsonResponse(200, {
        analyticsAuthenticated: true,
        csrfToken: 'csrf-test-token',
        analyticsConsentEpoch: bootstrapCount >= 3 ? EPOCH_B : EPOCH_A,
      });
    }
    if (url.endsWith('/me/analytics/') && options.method === 'DELETE') {
      return jsonResponse(200, {ok: true, consentEpoch: EPOCH_B});
    }
    if (url.endsWith('/events/batch/')) {
      const payload = JSON.parse(options.body);
      const event = payload.events[0];
      if (event.eventType === 'analytics_delivery_report') reports.push(event);
      if (event.eventType === 'analytics_delivery_report' && event.consentEpoch === EPOCH_A) {
        oldReportRequestId = event.requestId;
        // Model a response that is already on the wire and cannot be cancelled locally.
        return oldReportResponse.promise;
      }
      return acceptedBatch(options);
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  assert.equal(await analytics.initAnalytics(), true);
  assert.equal(analytics.track('page_viewed', {page: 'home'}), true);
  const staleFlush = analytics.flush();
  await waitUntil(() => oldReportRequestId, 'old-epoch delivery report did not start');

  assert.deepEqual(await analytics.deleteAnalyticsData(), {deleted: true});
  await waitUntil(
    () => harness.localStorage.getItem(EPOCH_KEY) === EPOCH_B,
    'collector did not install the rotated consent epoch',
  );
  assert.equal(analytics.track('page_viewed', {page: 'courses'}), true);

  oldReportResponse.resolve(jsonResponse(200, {
    results: [{requestId: oldReportRequestId, status: 'accepted'}],
  }));
  assert.equal(await staleFlush, false);
  assert.deepEqual(statsFor(harness), {
    generatedCount: 1,
    acknowledgedCount: 0,
    rejectedCount: 0,
    droppedCount: 0,
  });
  assert.equal(queueFor(harness).length, 1);
  assert.equal(queueFor(harness)[0].consentEpoch, EPOCH_B);

  harness.advance(3_000);
  assert.equal(await analytics.flush(), true);
  const epochBReport = reports.find((event) => event.consentEpoch === EPOCH_B);
  assert.ok(epochBReport, 'new epoch must emit an independent delivery report');
  assert.deepEqual(epochBReport.data, {
    acknowledgedCount: 1,
    rejectedCount: 0,
    droppedCount: 0,
    queueDepth: 0,
    generatedCount: 1,
  });
});
