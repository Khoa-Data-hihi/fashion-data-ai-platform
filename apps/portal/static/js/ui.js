/* UI helpers: element builder, formatting rules, states, shared components. No business maths here. */
(function () {
  'use strict';
  var UI = {};
  var DEFAULT_THROUGH = '2020-09-22';

  /* ---------- element builder (text is always inserted as text, never as HTML) ---------- */
  function append(el, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) { child.forEach(function (c) { append(el, c); }); return; }
    el.appendChild(child.nodeType ? child : document.createTextNode(String(child)));
  }
  UI.h = function (tag, attrs) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else el.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  };
  var h = UI.h;
  UI.replace = function (el) {
    el.textContent = '';
    for (var i = 1; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  };
  var uid = 0;
  UI.uid = function (p) { uid += 1; return (p || 'id') + '-' + uid; };

  /* ---------- formatting (en-US so separators are the same for every browser locale) ---------- */
  var nfCache = {};
  function nf(min, max) {
    var k = min + '/' + max;
    if (!nfCache[k]) nfCache[k] = new Intl.NumberFormat('en-US', { minimumFractionDigits: min, maximumFractionDigits: max });
    return nfCache[k];
  }
  var DASH = '\u2014';
  function ok(v) { return v !== null && v !== undefined && v !== '' && isFinite(v); }
  UI.fmt = {
    nil: DASH,
    number: function (v, dp) { return ok(v) ? nf(dp || 0, dp || 0).format(v) : DASH; },
    compact: function (v) {
      return ok(v) ? new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(v) : DASH;
    },
    /* value is a RATIO (0.254 -> "25.4%"); pass {points:true} when it is already in percent */
    percent: function (v, o) {
      o = o || {};
      if (!ok(v)) return DASH;
      return nf(0, o.dp === undefined ? 1 : o.dp).format(o.points ? v : v * 100) + '%';
    },
    /* prices are an index, never a currency: "0.032 price index" */
    priceIndex: function (v, o) {
      o = o || {};
      if (!ok(v)) return DASH;
      return nf(o.dp === undefined ? 3 : o.dp, o.dp === undefined ? 3 : o.dp).format(v) + (o.unit === false ? '' : ' price index');
    },
    /* change vs comparison period. kind: 'percent' (ratio) | 'points' (percentage points) | 'number'.
       goodWhen: 'up' | 'down' | 'none' decides the tone; tone is shown with an arrow and sign, never colour alone. */
    delta: function (v, o) {
      o = o || {};
      if (!ok(v)) return { text: DASH, tone: 'neutral', arrow: '\u25AC' };
      var kind = o.kind || 'percent', dp = o.dp === undefined ? 1 : o.dp;
      var body = kind === 'percent' ? nf(dp, dp).format(Math.abs(v) * 100) + '%'
        : kind === 'points' ? nf(dp, dp).format(Math.abs(v)) + ' pp' : nf(dp, dp).format(Math.abs(v));
      var zero = Math.abs(v) < Math.pow(10, -(dp + (kind === 'percent' ? 2 : 0))) / 2;
      var dir = zero ? 0 : v > 0 ? 1 : -1;
      var good = o.goodWhen || 'up';
      var tone = dir === 0 || good === 'none' ? 'neutral' : ((dir > 0) === (good === 'up') ? 'good' : 'bad');
      var arrow = dir === 0 ? '\u25AC' : dir > 0 ? '\u25B2' : '\u25BC';
      return { text: arrow + ' ' + (dir > 0 ? '+' : dir < 0 ? '\u2212' : '') + body, tone: tone, arrow: arrow };
    },
    week: function (iso) { return String(iso || '').replace(/^(\d{4})-?W?(\d{1,2})$/, function (_, y, w) { return y + '-W' + ('0' + w).slice(-2); }); }
  };
  UI.shortId = function (id) { id = String(id || ''); return id.length > 10 ? id.slice(0, 8) + '\u2026' : id; };

  /* ---------- states ---------- */
  UI.skeleton = function (lines) {
    var box = h('div', { class: 'skeleton-block', role: 'status', 'aria-live': 'polite' }, h('span', { class: 'sr-only', text: 'Loading\u2026' }));
    for (var i = 0; i < (lines || 3); i++) box.appendChild(h('span', { class: 'skeleton skeleton--' + Math.min(i + 1, 4), 'aria-hidden': 'true' }));
    return box;
  };
  UI.empty = function (title, message, extra) {
    return h('div', { class: 'state', role: 'status' }, h('p', { class: 'state__title', text: title || 'Nothing to show' }),
      message ? h('p', { text: message }) : null, extra || null);
  };
  UI.error = function (err, onRetry) {
    var msg = (err && err.message) || 'Something went wrong.';
    return h('div', { class: 'state state--error', role: 'alert' },
      h('p', { class: 'state__title', text: msg }),
      err && err.hint ? h('p', { text: err.hint }) : null,
      err && err.code ? h('p', { class: 'chart-card__note', text: 'Code: ' + err.code }) : null,
      onRetry ? h('button', { type: 'button', class: 'btn', onclick: onRetry }, 'Retry') : null);
  };

  /* ---------- banners, badges, chips ---------- */
  UI.banner = function (o) {
    return h('div', { class: 'banner banner--' + (o.tone || 'info'), role: o.tone === 'error' ? 'alert' : 'note' },
      h('div', null, o.title ? h('span', { class: 'banner__title', text: o.title + ' ' }) : null, o.text || ''));
  };
  UI.badge = function (text, kind) { return h('span', { class: 'badge badge--' + (kind || 'draft'), text: text }); };
  UI.draftBadge = function () { return UI.badge('Draft metric', 'draft'); };
  /* metric / report status -> badge (certified metrics need none) */
  UI.statusBadge = function (status) {
    if (status === 'draft') return UI.draftBadge();
    if (status === 'reviewed') return UI.badge('Reviewed', 'reviewed');
    if (status === 'published') return UI.badge('Published', 'published');
    return null;
  };
  /* inline caveat chip: rule code + plain words (text always visible, no colour-only meaning) */
  UI.caveatChip = function (code, text) {
    return h('span', { class: 'chip' }, code ? h('span', { class: 'chip__code', text: code }) : null, text);
  };
  /* a caveat is a plain string (what the API returns) or {rule,text}; returns {code, text} */
  function caveatParts(c) {
    if (typeof c !== 'string') return { code: c.rule || c.code || '', text: c.text || c.message || '' };
    var m = /\bBR\d{2}\b/.exec(c);
    return { code: m ? m[0] : '', text: c };
  }
  /* collapsible panel of data notes. caveats: [string | {rule,text}]; o: {title, open} */
  UI.caveatPanel = function (caveats, o) {
    o = o || {};
    var list = (caveats || []).map(caveatParts).filter(function (c) { return c.text; });
    if (!list.length) return null;
    var codes = [];
    list.forEach(function (c) { if (c.code && codes.indexOf(c.code) < 0) codes.push(c.code); });
    var summary = (o.title || 'Data notes for this page') + ' (' + list.length + ')' + (codes.length ? ': ' + codes.join(', ') : '');
    return UI.details({ summary: summary, open: o.open, className: 'details--notes' },
      h('ul', { class: 'caveat-list' }, list.map(function (c) {
        return h('li', { class: 'caveat' }, c.code ? h('span', { class: 'chip__code', text: c.code }) : null, h('span', { text: c.text }));
      })));
  };
  /* collapsible section (native <details>). o: {summary, open, className}; children: nodes */
  UI.details = function (o) {
    var kids = Array.prototype.slice.call(arguments, 1);
    return h('details', { class: 'details' + (o.className ? ' ' + o.className : ''), open: !!o.open },
      h('summary', { class: 'details__summary' }, o.summary), h('div', { class: 'details__body' }, kids));
  };
  /* status line: "Data as of <date>" and the dataset on its own line (said once, in the page header) */
  UI.asofContent = function (meta) {
    meta = meta || {};
    var label = meta.dataset_label || (meta.synthetic === false ? 'Full dataset' : 'Synthetic sample');
    label = label.charAt(0).toUpperCase() + label.slice(1);
    return [h('span', { class: 'asof__date', text: 'Data as of ' + (meta.data_through || DEFAULT_THROUGH) }),
      h('span', { class: 'asof__dataset', text: label })];
  };
  /* Page notes under the header: draft badge, period and the collapsed caveat panel (meta.caveats). Empty when nothing applies. */
  UI.dataBanner = function (meta) {
    meta = meta || {};
    var panel = UI.caveatPanel(meta.caveats);
    if (!panel && meta.status !== 'draft' && !meta.period) return null;
    return h('div', { class: 'data-banner', role: 'note' },
      meta.status === 'draft' ? UI.draftBadge() : null,
      meta.period ? h('span', { class: 'data-banner__period', text: 'Period: ' + meta.period }) : null,
      panel);
  };
  UI.footnote = function (o) {
    o = o || {};
    var parts = [];
    if (o.period) parts.push('Period: ' + o.period + '.');
    parts.push('Data as of ' + (o.dataThrough || DEFAULT_THROUGH) + '.');
    if (o.priceIndex) parts.push('Prices are a price index, not a currency.');
    if (o.sources && o.sources.length) parts.push('Metrics: ' + o.sources.join(', ') + '.');
    if (o.text) parts.push(o.text);
    return h('p', { class: 'page-footnote', text: parts.join(' ') });
  };

  /* ---------- page header, headline, filter bar, KPI tile, chart card, action ---------- */
  /* o: {title, purpose, headline, badges, meta, dataThrough}. The headline slot is filled later with ctx.setHeadline(text). */
  UI.pageHeader = function (o) {
    var meta = Object.assign({}, o.meta || {}, o.dataThrough ? { data_through: o.dataThrough } : {});
    return h('div', { class: 'page-header' },
      h('div', { class: 'page-header__text' },
        h('h1', { class: 'page-title', tabindex: '-1', id: 'page-title', text: o.title }),
        o.purpose ? h('p', { class: 'page-purpose', text: o.purpose }) : null,
        h('p', { class: 'page-headline', hidden: !o.headline, 'aria-live': 'polite', text: o.headline || '' }),
        o.badges && o.badges.length ? h('div', { class: 'page-header__badges' }, o.badges) : null),
      h('p', { class: 'asof' }, UI.asofContent(meta)));
  };
  /* stand-alone headline sentence (when a page needs one inside its body) */
  UI.headline = function (text) { return h('p', { class: 'page-headline', text: text }); };
  /* one concrete action: a link styled as a secondary button. o: {href, text, onClick, primary} */
  UI.action = function (o) {
    var cls = 'btn action' + (o.primary ? '' : ' btn--secondary');
    return o.href ? h('a', { class: cls, href: o.href }, o.text) : h('button', { type: 'button', class: cls, onclick: o.onClick }, o.text);
  };
  /* fields: [{name,label,options:[{value,label}]}]; values: {name: value}; onChange(name, value); actions: nodes */
  UI.filterBar = function (o) {
    var bar = h('form', { class: 'filter-bar', role: 'search', 'aria-label': o.label || 'Filters', onsubmit: function (e) { e.preventDefault(); } });
    (o.fields || []).forEach(function (f) {
      var id = UI.uid('f-' + f.name);
      var sel = h('select', { id: id, name: f.name, onchange: function () { o.onChange && o.onChange(f.name, sel.value); } },
        (f.options || []).map(function (op) { return h('option', { value: op.value, selected: String((o.values || {})[f.name]) === String(op.value) }, op.label); }));
      bar.appendChild(h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: id, text: f.label }), sel));
    });
    (o.actions || []).forEach(function (a) { bar.appendChild(a); });
    return bar;
  };
  /* o: {label, value, unit, delta:{text,tone}, compare, period, status, caveats:[{rule,text}], spark:{values,label,format}, compact}
     Put 2 to 4 tiles in a .kpi-row (they join into one strip); a compact tile (smaller value) suits a second row or a side card. */
  UI.kpiTile = function (o) {
    var badges = [];
    var sb = UI.statusBadge(o.status);
    if (sb) badges.push(sb);
    (o.caveats || []).forEach(function (c) { badges.push(UI.caveatChip(c.rule, c.text)); });
    var sparkHost = o.spark && window.Charts ? h('div', { class: 'kpi-tile__spark' }) : null;
    var tile = h('div', { class: 'kpi-tile' + (o.compact ? ' kpi-tile--compact' : '') },
      h('div', { class: 'kpi-tile__label', text: o.label }),
      h('div', { class: 'kpi-tile__row' },
        h('div', { class: 'kpi-tile__value' }, o.value === undefined ? DASH : o.value, o.unit ? h('span', { class: 'kpi-tile__unit', text: ' ' + o.unit }) : null),
        sparkHost),
      o.delta ? h('div', { class: 'kpi-tile__delta kpi-tile__delta--' + o.delta.tone }, o.delta.text,
        o.compare ? h('span', { class: 'kpi-tile__compare', text: ' ' + o.compare }) : null) : null,
      o.period ? h('div', { class: 'kpi-tile__period', text: o.period }) : null,
      badges.length ? h('div', { class: 'kpi-tile__badges' }, badges) : null);
    if (sparkHost) window.Charts.sparkline(sparkHost, o.spark.values, { label: o.spark.label || o.label, format: o.spark.format });
    return tile;
  };
  /* returns {card, body}: put charts in body. o: {title, sub, takeaway, note, titleLevel, actions:[nodes]}
     takeaway = the one sentence the chart proves (from API values); sub = unit and period. */
  UI.chartCard = function (o) {
    var body = h('div', { class: 'chart-card__body' });
    var card = h('section', { class: 'chart-card', 'aria-label': o.title },
      h('div', { class: 'chart-card__head' },
        h('div', { class: 'chart-card__heading' },
          h(o.titleLevel || 'h2', { class: 'chart-card__title', text: o.title }),
          o.takeaway ? h('p', { class: 'chart-card__takeaway', text: o.takeaway }) : null,
          o.sub ? h('p', { class: 'chart-card__sub', text: o.sub }) : null),
        o.actions && o.actions.length ? h('div', { class: 'chart-card__actions' }, o.actions) : null),
      body,
      o.note ? h('p', { class: 'chart-card__note', text: o.note }) : null);
    return { card: card, body: body };
  };

  /* ---------- sortable table ---------- */
  function cmp(a, b) {
    var an = a === null || a === undefined || a === '', bn = b === null || b === undefined || b === '';
    if (an || bn) return an === bn ? 0 : an ? 1 : -1;
    if (typeof a === 'number' && typeof b === 'number') return a - b;
    return String(a).localeCompare(String(b), 'en', { numeric: true, sensitivity: 'base' });
  }
  /* o: {caption, columns:[{key,label,num,sortable,format(v,row),render(row)->node,sortValue(row)}], rows, sort:{key,dir}, empty} */
  UI.table = function (o) {
    var cols = o.columns, rows = (o.rows || []).slice(), sort = o.sort || null;
    var wrap = h('div', { class: 'table-wrap' });
    function body() {
      var data = rows.slice();
      if (sort) {
        var c = cols.filter(function (x) { return x.key === sort.key; })[0];
        if (c) {
          var val = function (r) { return c.sortValue ? c.sortValue(r) : r[c.key]; };
          data = data.map(function (r, i) { return [r, i]; }).sort(function (x, y) {
            return (cmp(val(x[0]), val(y[0])) * (sort.dir === 'desc' ? -1 : 1)) || (x[1] - y[1]);
          }).map(function (p) { return p[0]; });
        }
      }
      return data;
    }
    function draw() {
      var head = h('tr', null, cols.map(function (c) {
        var active = sort && sort.key === c.key;
        var th = h('th', { scope: 'col', class: c.num ? 'num' : null, 'aria-sort': c.sortable === false ? null : active ? (sort.dir === 'desc' ? 'descending' : 'ascending') : 'none' });
        if (c.sortable === false) th.textContent = c.label;
        else th.appendChild(h('button', {
          type: 'button', class: 'data-table__sort',
          onclick: function () { sort = { key: c.key, dir: active && sort.dir === 'asc' ? 'desc' : 'asc' }; draw(); var b = wrap.querySelector('th[aria-sort] .data-table__sort[data-key="' + c.key + '"]'); if (b) b.focus(); },
          dataset: { key: c.key }
        }, c.label, h('span', { class: 'data-table__arrow', 'aria-hidden': 'true', text: active ? (sort.dir === 'desc' ? '\u25BC' : '\u25B2') : '\u2195' })));
        return th;
      }));
      var data = body();
      var tbody = h('tbody', null, data.length ? data.map(function (r) {
        return h('tr', null, cols.map(function (c, i) {
          var content = c.render ? c.render(r) : (c.format ? c.format(r[c.key], r) : (r[c.key] === null || r[c.key] === undefined ? DASH : r[c.key]));
          return h(i === 0 && o.rowHeader !== false ? 'th' : 'td', { scope: i === 0 && o.rowHeader !== false ? 'row' : null, class: c.num ? 'num' : null }, content);
        }));
      }) : [h('tr', null, h('td', { colspan: cols.length }, o.empty || 'No rows for this filter.'))]);
      UI.replace(wrap, h('table', { class: 'data-table' }, o.caption ? h('caption', { text: o.caption }) : null, h('thead', null, head), tbody));
    }
    draw();
    wrap.setRows = function (r) { rows = (r || []).slice(); draw(); };
    return wrap;
  };

  /* ---------- in-page tabs (WAI-ARIA tablist). o: {label, tabs:[{id,label,render(panel)}], selected} ---------- */
  UI.tabs = function (o) {
    var id = UI.uid('tabs'), rendered = {}, cur = 0;
    var list = h('div', { class: 'tabs__list', role: 'tablist', 'aria-label': o.label || 'Sections' });
    var root = h('div', { class: 'tabs' }, list);
    var btns = [], panels = [];
    o.tabs.forEach(function (t, i) {
      var b = h('button', { type: 'button', role: 'tab', class: 'tabs__tab', id: id + '-t' + i, 'aria-controls': id + '-p' + i, onclick: function () { select(i, true); } }, t.label);
      var p = h('div', { role: 'tabpanel', class: 'tabs__panel', id: id + '-p' + i, 'aria-labelledby': id + '-t' + i, tabindex: '0', hidden: true });
      btns.push(b); panels.push(p); list.appendChild(b); root.appendChild(p);
      b.addEventListener('keydown', function (e) {
        var n = o.tabs.length, j = null;
        if (e.key === 'ArrowRight') j = (i + 1) % n; else if (e.key === 'ArrowLeft') j = (i + n - 1) % n;
        else if (e.key === 'Home') j = 0; else if (e.key === 'End') j = n - 1;
        if (j !== null) { e.preventDefault(); select(j, true); }
      });
    });
    function select(i, focus) {
      cur = i;
      btns.forEach(function (b, k) { b.setAttribute('aria-selected', k === i ? 'true' : 'false'); b.tabIndex = k === i ? 0 : -1; panels[k].hidden = k !== i; });
      if (!rendered[i]) { rendered[i] = true; o.tabs[i].render(panels[i]); }
      if (focus) btns[i].focus();
    }
    select(o.selected || 0, false);
    root.select = select;
    return root;
  };

  /* ---------- toast + clipboard ---------- */
  UI.toast = function (message, o) {
    var region = document.getElementById('toast-region');
    if (!region) { region = h('div', { id: 'toast-region', class: 'toast-region', role: 'status', 'aria-live': 'polite' }); document.body.appendChild(region); }
    var t = h('div', { class: 'toast' + (o && o.tone === 'error' ? ' toast--error' : ''), text: message });
    region.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, (o && o.ms) || 4000);
  };
  UI.copy = function (text) {
    function fallback() {
      var ta = h('textarea', { 'aria-hidden': 'true', class: 'clipboard-proxy' }); ta.value = text; document.body.appendChild(ta); ta.select();
      var done = false; try { done = document.execCommand('copy'); } catch (e) { done = false; }
      document.body.removeChild(ta); return done;
    }
    var p = navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(text).then(function () { return true; }, fallback) : Promise.resolve(fallback());
    return p.then(function (okk) { UI.toast(okk ? 'Copied ' + UI.shortId(text) : 'Could not copy', { tone: okk ? 'info' : 'error' }); return okk; });
  };
  /* shortened id + copy button (the full id is only copied, never displayed) */
  UI.copyId = function (id) {
    return h('span', { class: 'copy-id' }, h('span', { text: UI.shortId(id), title: 'Shortened id' }),
      h('button', { type: 'button', class: 'btn btn--secondary', 'aria-label': 'Copy full id ' + UI.shortId(id), onclick: function () { UI.copy(String(id)); } }, 'Copy'));
  };

  window.UI = UI;
})();
