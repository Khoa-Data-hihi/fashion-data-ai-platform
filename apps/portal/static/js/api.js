/* Fetch wrapper for the portal API. Resolves to {data, meta}; rejects with ApiError.
   Add ?mock=1 to the page URL to read fixtures from static/mock/<path-without-/api/>.json instead. */
(function () {
  'use strict';
  var TTL_MS = 60000;
  var cache = new Map();

  function ApiError(code, message, hint, status) {
    var e = new Error(message || 'Request failed');
    e.name = 'ApiError'; e.code = code || 'error'; e.hint = hint || ''; e.status = status || 0;
    return e;
  }

  function isMock() { return new URLSearchParams(window.location.search).get('mock') === '1'; }

  function buildUrl(path, params) {
    var base = (window.FDP_API_BASE || '').replace(/\/$/, '');
    var q = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) {
      var v = params[k];
      if (v !== undefined && v !== null && v !== '') q.set(k, v);
    });
    var qs = q.toString();
    return base + path + (qs ? (path.indexOf('?') >= 0 ? '&' : '?') + qs : '');
  }

  function mockUrl(path) {
    return 'mock/' + path.split('?')[0].replace(/^\/?api\//, '').replace(/^\//, '') + '.json';
  }

  function request(method, path, params, body, opts) {
    opts = opts || {};
    var mock = isMock();
    var url = mock ? mockUrl(path) : buildUrl(path, params);
    var key = (mock ? 'mock:' : '') + buildUrl(path, params);
    var cacheable = method === 'GET' && !opts.fresh;
    if (cacheable) {
      var hit = cache.get(key);
      if (hit && Date.now() - hit.t < TTL_MS) return Promise.resolve(hit.v);
    }
    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, opts.timeout || 15000);
    var init = { method: mock ? 'GET' : method, signal: ctrl.signal, headers: { Accept: 'application/json' } };
    if (!mock && body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    return fetch(url, init).then(function (res) {
      return res.text().then(function (txt) {
        var parsed = null;
        try { parsed = txt ? JSON.parse(txt) : null; } catch (e) { parsed = null; }
        if (!res.ok || (parsed && typeof parsed === 'object' && parsed.error)) {
          var er = (parsed && parsed.error) || {};
          throw ApiError(er.code || 'http_' + res.status,
            er.message || (mock ? 'No mock fixture at ' + url : res.statusText || 'Request failed'),
            er.hint || '', res.status);
        }
        if (parsed === null) throw ApiError('bad_response', 'The server returned an empty or non-JSON answer.', 'Try again; if it persists check the portal logs.', res.status);
        var out = (typeof parsed === 'object' && 'data' in parsed)
          ? { data: parsed.data, meta: parsed.meta || {} } : { data: parsed, meta: {} };
        if (cacheable) cache.set(key, { t: Date.now(), v: out });
        return out;
      });
    }, function (err) {
      if (err && err.name === 'AbortError') throw ApiError('timeout', 'The request took too long.', 'Check that the portal server is running, then retry.');
      throw ApiError('network', 'Could not reach the portal API.', 'Start it with: uv run uvicorn apps.portal.main:app', 0);
    }).finally(function () { clearTimeout(timer); });
  }

  window.Api = {
    ApiError: ApiError,
    mock: isMock,
    get: function (path, params, opts) { return request('GET', path, params, undefined, opts); },
    post: function (path, body, opts) { return request('POST', path, null, body, opts); },
    clearCache: function () { cache.clear(); }
  };
})();
