/* Dependency-free SVG chart library. Styling: css/charts.css. Colours: tokens only (CSS variables).
   API: Charts.line | bar | stacked | heatmap | sparkline | waterfall | contribution | scatter (el, data, opts).
   Every chart: responsive (viewBox = real width + ResizeObserver), svg role="img" + aria-label, keyboard-focusable
   marks with tooltips, "Show data table" toggle. Charts never compute business numbers: they draw what they get. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var DASH = '—';
  var uidc = 0;

  /* ---------- tiny DOM helpers ---------- */
  function s(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined) return;
      if (k === 'text') e.textContent = v;
      else if ((k === 'fill' || k === 'stroke') && String(v).indexOf('var(') === 0) e.style[k] = v;
      else e.setAttribute(k, v);
    });
    if (parent) parent.appendChild(e);
    return e;
  }
  function h(tag, attrs) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
      else e.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) {
      var c = arguments[i];
      if (c === null || c === undefined || c === false) continue;
      (Array.isArray(c) ? c : [c]).forEach(function (x) { e.appendChild(x.nodeType ? x : document.createTextNode(String(x))); });
    }
    return e;
  }

  /* ---------- colour (tokens) ---------- */
  function color(i) { return i < 8 ? 'var(--series-' + (i + 1) + ')' : 'var(--series-other)'; }
  var SEQ = ['var(--seq-1)', 'var(--seq-2)', 'var(--seq-3)', 'var(--seq-4)', 'var(--seq-5)', 'var(--seq-6)'];
  var DIV = ['var(--div-neg-3)', 'var(--div-neg-2)', 'var(--div-neg-1)', 'var(--div-mid)', 'var(--div-pos-1)', 'var(--div-pos-2)', 'var(--div-pos-3)'];
  var POS = 'var(--div-pos-2)', NEG = 'var(--div-neg-2)', TOTAL = 'var(--seq-6)';
  /* Label ink on a token fill, resolved at run time from the CSS tokens: dark or white text if one reaches 4.5:1, else null. */
  var inkCache = {};
  function lumOf(hex) {
    var c = [1, 3, 5].map(function (i) { var v = parseInt(hex.substr(i, 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function tokenHex(v) {
    var m = /var\((--[\w-]+)\)/.exec(v || ''); if (!m) return null;
    var hex = getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim();
    return /^#[0-9a-f]{6}$/i.test(hex) ? hex : null;
  }
  function inkOn(fill) {
    if (fill in inkCache) return inkCache[fill];
    var hex = tokenHex(fill), res = null;
    if (hex) {
      var l = lumOf(hex), dark = tokenHex('var(--color-text)'), white = tokenHex('var(--color-text-on-accent)');
      var cd = dark ? (l + 0.05) / (lumOf(dark) + 0.05) : 0, cw = white ? (lumOf(white) + 0.05) / (l + 0.05) : 0;
      res = cd >= cw ? (cd >= 4.5 ? 'var(--color-text)' : null) : (cw >= 4.5 ? 'var(--color-text-on-accent)' : null);
    }
    inkCache[fill] = res; return res;
  }
  /* value label inside a coloured mark; where no ink reaches 4.5:1 it sits on a small surface-coloured pill */
  function cellLabel(svg, cx, cy, str, fill, maxWidth) {
    var ink = inkOn(fill), w = tw(str, 12, 600);
    if (ink) { if (w + 8 > maxWidth) return; text(svg, cx, cy + 4, str, 'chart__cell-text', 'middle', { style: 'fill:' + ink + ';pointer-events:none' }); return; }
    if (w + 14 > maxWidth) return;
    s('rect', { x: cx - w / 2 - 4, y: cy - 8, width: w + 8, height: 16, rx: 3, class: 'chart__pill' }, svg);
    text(svg, cx, cy + 4, str, 'chart__cell-text', 'middle', { style: 'fill:var(--color-text);pointer-events:none' });
  }

  /* ---------- number formats ---------- */
  var nfc = {};
  function NF(min, max) { var k = min + '/' + max; return nfc[k] || (nfc[k] = new Intl.NumberFormat('en-US', { minimumFractionDigits: min, maximumFractionDigits: max })); }
  var compactNF = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
  var FORMATS = {
    int: function (v) { return NF(0, 0).format(v); },
    dec1: function (v) { return NF(1, 1).format(v); },
    dec2: function (v) { return NF(2, 2).format(v); },
    dec3: function (v) { return NF(3, 3).format(v); },
    dec4: function (v) { return NF(4, 4).format(v); },
    index: function (v) { return NF(3, 3).format(v); },             /* price index (never a currency) */
    percent: function (v) { return NF(0, 1).format(v * 100) + '%'; },  /* v is a ratio: 0.25 -> 25% */
    percent_points: function (v) { return NF(0, 1).format(v) + '%'; }, /* v already in percent */
    compact: function (v) { return compactNF.format(v); }
  };
  function fmtFn(f) {
    if (typeof f === 'function') return f;
    return FORMATS[f || 'int'] || FORMATS.int;
  }
  var DP = { dec1: 1, dec2: 2, dec3: 3, dec4: 4, index: 3, int: 0 };
  /* tick formatter for a scale ns={min,max,step}: compact above 10,000, extra decimals when ticks would repeat */
  function axisFmt(f, ns) {
    var maxAbs = Math.max(Math.abs(ns.min), Math.abs(ns.max));
    if ((f === undefined || DP[f] !== undefined) && maxAbs >= 10000) return FORMATS.compact;
    var dp = f === undefined ? 0 : DP[f];
    if (dp !== undefined && ns.step < 1) {
      var need = Math.min(6, Math.ceil(-Math.log10(ns.step) - 1e-9));
      if (need > dp) return function (v) { return NF(need, need).format(v); };
    }
    return fmtFn(f);
  }
  function signed(fn) { return function (v) { return v > 0 ? '+' + fn(v) : v < 0 ? '−' + fn(-v) : fn(v); }; }
  function show(fn, v) { return v === null || v === undefined || !isFinite(v) ? DASH : fn(v); }

  /* ---------- text measuring ---------- */
  var mctx = null, fontFam = null;
  function tw(str, size, weight) {
    if (!mctx) { mctx = document.createElement('canvas').getContext('2d'); fontFam = getComputedStyle(document.body).fontFamily || 'sans-serif'; }
    mctx.font = (weight || 400) + ' ' + (size || 12) + 'px ' + fontFam;
    return mctx.measureText(String(str)).width;
  }
  function trunc(str, maxW, size, weight) {
    str = String(str);
    if (tw(str, size, weight) <= maxW) return str;
    var lo = 0, hi = str.length;
    while (lo < hi) { var mid = Math.ceil((lo + hi) / 2); if (tw(str.slice(0, mid) + '…', size, weight) <= maxW) lo = mid; else hi = mid - 1; }
    return lo > 0 ? str.slice(0, lo) + '…' : '…';
  }
  function maxW(list, size, weight) { return list.length ? Math.max.apply(null, list.map(function (t) { return tw(t, size, weight); })) : 0; }

  /* ---------- scales ---------- */
  function niceNum(x) { var e = Math.floor(Math.log10(x)), f = x / Math.pow(10, e); return (f <= 1.5 ? 1 : f <= 3 ? 2 : f <= 7 ? 5 : 10) * Math.pow(10, e); }
  function niceScale(min, max, n) {
    if (min === max) { if (min === 0) { max = 1; } else { var p = Math.abs(min) * 0.1; min -= p; max += p; } }
    var step = niceNum((max - min) / (n || 5)), lo = Math.floor(min / step + 1e-9) * step, hi = Math.ceil(max / step - 1e-9) * step, t = [];
    for (var v = lo; v <= hi + step / 2; v += step) t.push(+v.toPrecision(12));
    return { min: lo, max: hi, ticks: t, step: step };
  }
  function lin(d0, d1, r0, r1) { return function (v) { return d1 === d0 ? (r0 + r1) / 2 : r0 + (v - d0) / (d1 - d0) * (r1 - r0); }; }

  /* bar with a 4px rounded data end and a square baseline end. dir = the rounded side. */
  function barPath(x, y, w, hh, dir, r) {
    var horiz = dir === 'right' || dir === 'left';
    r = Math.max(0, Math.min(r, (horiz ? w : hh) / 2, (horiz ? hh : w) / 2));
    var x2 = x + w, y2 = y + hh;
    if (dir === 'right') return 'M' + x + ',' + y + 'H' + (x2 - r) + 'Q' + x2 + ',' + y + ' ' + x2 + ',' + (y + r) + 'V' + (y2 - r) + 'Q' + x2 + ',' + y2 + ' ' + (x2 - r) + ',' + y2 + 'H' + x + 'Z';
    if (dir === 'left') return 'M' + x2 + ',' + y + 'H' + (x + r) + 'Q' + x + ',' + y + ' ' + x + ',' + (y + r) + 'V' + (y2 - r) + 'Q' + x + ',' + y2 + ' ' + (x + r) + ',' + y2 + 'H' + x2 + 'Z';
    if (dir === 'up') return 'M' + x + ',' + y2 + 'V' + (y + r) + 'Q' + x + ',' + y + ' ' + (x + r) + ',' + y + 'H' + (x2 - r) + 'Q' + x2 + ',' + y + ' ' + x2 + ',' + (y + r) + 'V' + y2 + 'Z';
    return 'M' + x + ',' + y + 'H' + x2 + 'V' + (y2 - r) + 'Q' + x2 + ',' + y2 + ' ' + (x2 - r) + ',' + y2 + 'H' + (x + r) + 'Q' + x + ',' + y2 + ' ' + x + ',' + (y2 - r) + 'Z';
  }

  /* ---------- keyboard roving over marks (one tab stop; arrows move) ---------- */
  function rove(marks, o) {
    var cur = 0;
    marks.forEach(function (m, i) {
      m.setAttribute('tabindex', i === 0 ? '0' : '-1');
      m.addEventListener('focus', function () { marks[cur].setAttribute('tabindex', '-1'); cur = i; m.setAttribute('tabindex', '0'); o.onActive(i, m, 'focus'); });
      m.addEventListener('blur', function () { o.onLeave(i, m); });
      m.addEventListener('keydown', function (e) {
        var n = marks.length, cols = o.cols || 1, j = null;
        if (cols > 1) {
          if (e.key === 'ArrowRight') j = i + 1; else if (e.key === 'ArrowLeft') j = i - 1;
          else if (e.key === 'ArrowDown') j = i + cols; else if (e.key === 'ArrowUp') j = i - cols;
        } else {
          if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = i + 1; else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = i - 1;
        }
        if (e.key === 'Home') j = 0; else if (e.key === 'End') j = n - 1;
        if (j !== null && j >= 0 && j < n) { e.preventDefault(); marks[j].focus(); }
        else if (e.key === 'Escape') o.onLeave(i, m);
      });
      m.addEventListener('pointerenter', function (e) { o.onActive(i, m, 'pointer', e); });
      m.addEventListener('pointermove', function (e) { o.onActive(i, m, 'pointer', e); });
      m.addEventListener('pointerleave', function () { o.onLeave(i, m); });
    });
  }
  function highlight(marks, m) { marks.forEach(function (x) { x.classList.remove('is-active'); }); m.classList.add('is-active'); }
  function pt(e, api, node) { return e && e.clientX !== undefined ? [e.clientX, e.clientY] : api.anchor(node); }

  /* ---------- chart shell: legend, svg host, tooltip, notes, data-table toggle, resize ---------- */
  function shell(el, cfg) {
    if (el.__chart) el.__chart.destroy();
    el.textContent = '';
    var id = 'chart-' + (++uidc);
    var root = h('div', { class: 'chart', 'data-chart': cfg.type });
    var scroll = h('div', { class: 'chart__scroll' });
    var live = h('span', { class: 'sr-only', 'aria-live': 'polite' });
    var tip = h('div', { class: 'chart__tooltip', hidden: true, 'aria-hidden': 'true' });
    var notes = h('div', { class: 'chart__notes' });
    var tableBox = h('div', { class: 'chart__table table-wrap', id: id + '-table', hidden: true });
    var toggle = h('button', { type: 'button', class: 'btn btn--secondary chart__toggle', 'aria-expanded': 'false', 'aria-controls': id + '-table' }, 'Show data table');
    var legendEl = null;
    if (cfg.legend && cfg.legend.length >= 2) {
      legendEl = h('ul', { class: 'chart-legend', 'aria-label': 'Legend' }, cfg.legend.map(function (it) {
        var sw = h('span', { class: 'chart-legend__swatch' + (it.line ? ' chart-legend__swatch--line' : ''), 'aria-hidden': 'true' });
        if (it.line) sw.style.borderTopColor = it.color; else sw.style.background = it.color;
        return h('li', { class: 'chart-legend__item' }, sw, it.label);
      }));
    }
    if (legendEl) root.appendChild(legendEl);
    root.appendChild(scroll); root.appendChild(tip); root.appendChild(live);
    root.appendChild(notes); root.appendChild(h('div', { class: 'chart__actions' }, toggle)); root.appendChild(tableBox);
    el.appendChild(root);

    var t = cfg.table;
    tableBox.appendChild(h('table', { class: 'data-table' }, h('caption', { text: t.caption }),
      h('thead', null, h('tr', null, t.head.map(function (c, i) { return h('th', { scope: 'col', class: i > 0 ? 'num' : null }, c); }))),
      h('tbody', null, t.rows.map(function (r) {
        return h('tr', null, r.map(function (c, i) { return i === 0 ? h('th', { scope: 'row' }, c) : h('td', { class: 'num' }, c); }));
      }))));
    function setTable(open) {
      tableBox.hidden = !open; toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.textContent = open ? 'Hide data table' : 'Show data table';
    }
    toggle.addEventListener('click', function () { setTable(tableBox.hidden); });
    if (cfg.tableOpen) setTable(true);

    var api = {
      root: root,
      announce: function (txt) { live.textContent = txt; },
      showTip: function (o, cx, cy) {
        tip.textContent = '';
        if (o.title) tip.appendChild(h('div', { class: 'chart__tooltip-title', text: o.title }));
        (o.rows || []).forEach(function (r) {
          var row = h('div', { class: 'chart__tooltip-row' });
          if (r.color) { var k = h('span', { class: 'chart__tooltip-key' }); k.style.borderTopColor = r.color; row.appendChild(k); }
          row.appendChild(h('span', { class: 'chart__tooltip-name', text: r.label }));
          if (r.value !== '') row.appendChild(h('span', { class: 'chart__tooltip-value', text: r.value }));
          tip.appendChild(row);
        });
        tip.hidden = false;
        var rr = root.getBoundingClientRect(), tipW = tip.offsetWidth, tipH = tip.offsetHeight;
        var x = cx - rr.left + 14, y = cy - rr.top - tipH - 8;
        if (x + tipW > rr.width) x = cx - rr.left - tipW - 14;
        if (x < 0) x = 0;
        if (y < 0) y = cy - rr.top + 16;
        tip.style.left = x + 'px'; tip.style.top = y + 'px';
      },
      hideTip: function () { tip.hidden = true; },
      anchor: function (node) { var b = node.getBoundingClientRect(); return [b.left + b.width / 2, b.top]; }
    };

    var lastW = -1, raf = 0, svg = null;
    function render(force) {
      var W = Math.floor(scroll.clientWidth || root.clientWidth || 0);
      if (!W || (!force && Math.abs(W - lastW) < 1)) return;
      lastW = W;
      api.hideTip();
      var out = cfg.draw(W, api), newSvg = out.svg;
      newSvg.setAttribute('role', 'img');
      newSvg.setAttribute('aria-label', cfg.label);
      newSvg.setAttribute('focusable', 'false');
      if (svg) scroll.replaceChild(newSvg, svg); else scroll.appendChild(newSvg);
      svg = newSvg;
      if (parseFloat(newSvg.getAttribute('width')) > W + 1) {
        scroll.setAttribute('tabindex', '0'); scroll.setAttribute('role', 'region'); scroll.setAttribute('aria-label', 'Scrollable chart: ' + (cfg.title || cfg.type));
      } else { scroll.removeAttribute('tabindex'); scroll.removeAttribute('role'); scroll.removeAttribute('aria-label'); }
      notes.textContent = '';
      (out.notes || []).forEach(function (n) { notes.appendChild(n.nodeType ? n : h('p', { text: n })); });
    }
    var ro = null;
    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () { cancelAnimationFrame(raf); raf = requestAnimationFrame(function () { render(false); }); });
      ro.observe(root);
    }
    render(true);
    var handle = {
      el: el, redraw: function () { render(true); },
      destroy: function () { if (ro) ro.disconnect(); cancelAnimationFrame(raf); el.textContent = ''; el.__chart = null; }
    };
    el.__chart = handle;
    return handle;
  }

  function summaryList(parts, max) { max = max || 5; return parts.slice(0, max).join('; ') + (parts.length > max ? '; and ' + (parts.length - max) + ' more (see data table)' : ''); }
  function lead(opts) { return opts.label || (opts.title ? opts.title + '. ' : ''); }
  function emptyChart(el, opts) {
    if (el.__chart) el.__chart.destroy();
    el.textContent = '';
    el.appendChild(h('div', { class: 'chart__empty', role: 'status', text: (opts && opts.emptyText) || 'No data to chart for this selection.' }));
    return { redraw: function () {}, destroy: function () { el.textContent = ''; } };
  }
  function svgRoot(W, H) { return s('svg', { viewBox: '0 0 ' + W + ' ' + H, width: W, height: H }); }
  function text(parent, x, y, str, cls, anchor, extra) { return s('text', Object.assign({ x: x, y: y, class: cls, 'text-anchor': anchor || 'start', text: str }, extra || {}), parent); }

  /* =====================================================================
     LINE  Charts.line(el, series, opts)
     series: [{name, values:[numbers|null], color?}]
     opts: x:[category labels] (required), format, yLabel, xLabel, title, label, baseline 'auto'|'zero'|'data',
           area (single series only), height, directLabels (default true), tableOpen, emptyText,
           bands:[{from,to,label}] shaded period (e.g. COVID), markers:[{x,label}] numbered user annotations
     ===================================================================== */
  function line(el, series, opts) {
    opts = opts || {}; series = (series || []).filter(function (x) { return x && x.values; });
    var cats = opts.x || (series[0] ? series[0].values.map(function (_, i) { return String(i + 1); }) : []), n = cats.length;
    if (!series.length || !n) return emptyChart(el, opts);
    var many = series.length > 5, single = series.length === 1, fmt = fmtFn(opts.format);
    var all = []; series.forEach(function (sr) { sr.values.forEach(function (v) { if (v !== null && v !== undefined && isFinite(v)) all.push(v); }); });
    var dmin = Math.min.apply(null, all), dmax = Math.max.apply(null, all), mode = opts.baseline || 'auto';
    var cropped = mode === 'data' || (mode === 'auto' && dmin > 0 && dmin > 0.6 * dmax);
    var ns = niceScale(cropped ? dmin - (dmax - dmin) * 0.1 : Math.min(0, dmin), dmax + (cropped ? (dmax - dmin) * 0.1 : 0), 5);
    if (!cropped) ns.min = Math.min(ns.min, 0);
    var colors = series.map(function (sr, i) { return sr.color || color(i); });
    var markers = (opts.markers || []).filter(function (m) { return cats.indexOf(m.x) >= 0; });
    var bands = (opts.bands || []).filter(function (b) { return cats.indexOf(b.from) >= 0 && cats.indexOf(b.to) >= 0; });
    function lastIdx(sr) { for (var i = sr.values.length - 1; i >= 0; i--) if (sr.values[i] !== null && sr.values[i] !== undefined) return i; return -1; }
    function firstVal(sr) { for (var i = 0; i < sr.values.length; i++) if (sr.values[i] !== null && sr.values[i] !== undefined) return sr.values[i]; return null; }
    var label = lead(opts) + (single ? series[0].name + ': ' : '') + n + ' points from ' + cats[0] + ' to ' + cats[n - 1] + '. ' +
      summaryList(series.map(function (sr) { var li = lastIdx(sr); return sr.name + ' went from ' + show(fmt, firstVal(sr)) + ' to ' + show(fmt, li >= 0 ? sr.values[li] : null); }), 5) +
      (cropped ? '. The vertical axis does not start at zero.' : '.');
    var tbl = { caption: (opts.title || 'Line chart') + ' data' + (opts.yLabel ? ' (' + opts.yLabel + ')' : ''), head: [opts.xLabel || 'Period'].concat(series.map(function (x) { return x.name; })),
      rows: cats.map(function (c, i) { return [c].concat(series.map(function (sr) { return show(fmt, sr.values[i]); })); }) };

    return shell(el, {
      type: 'line', title: opts.title, label: label, table: tbl, tableOpen: many || opts.tableOpen,
      legend: single ? null : series.map(function (sr, i) { return { label: sr.name, color: colors[i], line: true }; }),
      draw: function (W, api) {
        var narrow = W < 520, H = opts.height || Math.max(240, Math.min(360, Math.round(W * 0.42)));
        var af = axisFmt(opts.format, ns), yw = maxW(ns.ticks.map(af), 12);
        var direct = !narrow && opts.directLabels !== false;
        var ends = series.map(function (sr) { var li = lastIdx(sr); return li < 0 ? null : (single ? '' : sr.name + ' ') + show(fmt, sr.values[li]); });
        var maxEnd = direct ? Math.min(maxW(ends.filter(Boolean), 12, 600), W * 0.3) : 0;
        var top = (opts.yLabel ? 24 : 12) + (markers.length ? 18 : 0), bottom = 26 + (opts.xLabel ? 18 : 0);
        var left = Math.ceil(yw) + 12, right = direct ? maxEnd + 22 : 14, pw = W - left - right, ph = H - top - bottom;
        var X = function (i) { return left + (n === 1 ? pw / 2 : i * pw / (n - 1)); }, Y = lin(ns.min, ns.max, top + ph, top), svg = svgRoot(W, H);
        if (opts.yLabel) text(svg, 0, 12, opts.yLabel, 'chart__axis-title');
        bands.forEach(function (b) {
          var x0 = X(cats.indexOf(b.from)), x1 = X(cats.indexOf(b.to));
          s('rect', { x: x0, y: top, width: Math.max(2, x1 - x0), height: ph, class: 'chart__band' }, svg);
          if (b.label) text(svg, x0 + 4, top + 12, trunc(b.label, Math.max(30, x1 - x0 - 8), 12), 'chart__band-label');
        });
        ns.ticks.forEach(function (t) {
          s('line', { x1: left, x2: left + pw, y1: Y(t), y2: Y(t), class: t === 0 || (cropped && t === ns.min) ? 'chart__axis' : 'chart__grid' }, svg);
          text(svg, left - 8, Y(t) + 4, af(t), 'chart__tick', 'end');
        });
        var step = Math.max(1, Math.ceil((maxW(cats, 12) + 14) / (n > 1 ? pw / (n - 1) : pw)));
        cats.forEach(function (c, i) { if (i % step !== 0) return; var hw = tw(c, 12) / 2, xx = X(i); text(svg, xx, top + ph + 18, c, 'chart__tick', xx - hw < 0 ? 'start' : xx + hw > W ? 'end' : 'middle'); });
        if (opts.xLabel) text(svg, left + pw / 2, H - 4, opts.xLabel, 'chart__axis-title', 'middle');
        series.forEach(function (sr, si) {
          var d = '', pen = false, lastp = null;
          sr.values.forEach(function (v, i) {
            if (v === null || v === undefined || !isFinite(v)) { pen = false; return; }
            d += (pen ? 'L' : 'M') + X(i).toFixed(1) + ',' + Y(v).toFixed(1); pen = true; lastp = i;
          });
          if (opts.area && single && lastp !== null) s('path', { d: d + 'L' + X(lastp) + ',' + Y(Math.max(ns.min, 0)) + 'L' + X(0) + ',' + Y(Math.max(ns.min, 0)) + 'Z', class: 'chart__area', fill: colors[si] }, svg);
          s('path', { d: d, class: 'chart__line', stroke: colors[si] }, svg);
        });
        var lbls = [];
        series.forEach(function (sr, si) {
          var li = lastIdx(sr); if (li < 0) return;
          s('circle', { cx: X(li), cy: Y(sr.values[li]), r: 4, class: 'chart__dot', fill: colors[si] }, svg);
          if (direct && ends[si]) lbls.push({ y: Y(sr.values[li]), t: ends[si], x: X(li) });
        });
        lbls.sort(function (a, b) { return a.y - b.y; });
        var lastY = -99, skipped = 0;
        lbls.forEach(function (l) { if (l.y - lastY >= 14) { text(svg, l.x + 10, l.y + 4, trunc(l.t, maxEnd, 12, 600), 'chart__value chart__label--direct'); lastY = l.y; } else skipped++; });
        var mnotes = null;
        if (markers.length) {
          markers.forEach(function (m, k) {
            var mx = X(cats.indexOf(m.x)); s('line', { x1: mx, x2: mx, y1: top - 4, y2: top + ph, class: 'chart__marker-line' }, svg);
            var g = s('g', { tabindex: '0', 'aria-label': 'Annotation ' + (k + 1) + ': ' + m.x + ', ' + m.label }, svg);
            s('circle', { cx: mx, cy: top - 10, r: 8, class: 'chart__marker-flag' }, g);
            text(g, mx, top - 6.5, String(k + 1), 'chart__marker-num', 'middle');
            var tipf = function (ev) { var a = pt(ev, api, g); api.showTip({ title: m.x, rows: [{ label: m.label, value: '' }] }, a[0], a[1]); };
            g.addEventListener('focus', function () { tipf(); }); g.addEventListener('blur', api.hideTip);
            g.addEventListener('pointerenter', tipf); g.addEventListener('pointerleave', api.hideTip);
          });
          mnotes = h('div', null, h('span', { text: 'Annotations:' }), h('ol', null, markers.map(function (m) { return h('li', { text: m.x + ': ' + m.label }); })));
        }
        var cross = s('line', { y1: top, y2: top + ph, class: 'chart__crosshair', style: 'display:none' }, svg);
        var dots = series.map(function (_, si) { return s('circle', { r: 4, class: 'chart__dot', fill: colors[si], style: 'display:none' }, svg); });
        var cur = n - 1;
        var overlay = s('rect', { x: left, y: top, width: pw, height: ph, class: 'chart__overlay', tabindex: '0', 'aria-label': 'Chart values. Use the left and right arrow keys to read each period.' }, svg);
        function activate(i, cx, cy, kb) {
          cur = Math.max(0, Math.min(n - 1, i));
          var x = X(cur); cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.style.display = '';
          var rows = [];
          series.forEach(function (sr, si) {
            var v = sr.values[cur], ok = v !== null && v !== undefined && isFinite(v);
            dots[si].style.display = ok ? '' : 'none'; if (ok) { dots[si].setAttribute('cx', x); dots[si].setAttribute('cy', Y(v)); }
            rows.push({ label: sr.name, value: show(fmt, v), color: colors[si] });
          });
          if (cx === undefined) { var b = svg.getBoundingClientRect(); cx = b.left + x; cy = b.top + top + ph / 2; }
          api.showTip({ title: cats[cur], rows: rows }, cx, cy);
          if (kb) api.announce(cats[cur] + ': ' + rows.map(function (r) { return r.label + ' ' + r.value; }).join(', '));
        }
        function leave() { cross.style.display = 'none'; dots.forEach(function (d) { d.style.display = 'none'; }); api.hideTip(); }
        overlay.addEventListener('pointermove', function (e) { var b = svg.getBoundingClientRect(); activate(n === 1 ? 0 : Math.round((e.clientX - b.left - left) / pw * (n - 1)), e.clientX, e.clientY, false); });
        overlay.addEventListener('pointerleave', function () { if (document.activeElement !== overlay) leave(); });
        overlay.addEventListener('focus', function () { activate(cur, undefined, undefined, true); });
        overlay.addEventListener('blur', leave);
        overlay.addEventListener('keydown', function (e) {
          var j = null;
          if (e.key === 'ArrowRight') j = cur + 1; else if (e.key === 'ArrowLeft') j = cur - 1; else if (e.key === 'Home') j = 0; else if (e.key === 'End') j = n - 1;
          if (e.key === 'Escape') { leave(); return; }
          if (j !== null) { e.preventDefault(); activate(j, undefined, undefined, true); }
        });
        var notes = [];
        if (cropped) notes.push('Vertical axis does not start at zero.');
        if (skipped) notes.push('Some end labels are hidden because lines end close together; use the legend or hover.');
        if (mnotes) notes.push(mnotes);
        return { svg: svg, notes: notes };
      }
    });
  }

  /* =====================================================================
     BAR  Charts.bar(el, items, opts)   items: [{label, value, color?}]
     opts: orientation 'horizontal'(default)|'vertical', sort 'desc'(default)|'asc'|'abs'|false, format, unit,
           title, label, signed (colour by sign + explicit +/- labels), valueLabels (default true), categoryLabel, tableOpen
     ===================================================================== */
  function bar(el, items, opts, kind) {
    opts = opts || {}; items = (items || []).filter(function (x) { return x && x.value !== null && x.value !== undefined && isFinite(x.value); });
    if (!items.length) return emptyChart(el, opts);
    var data = items.slice(), sort = opts.sort === undefined ? 'desc' : opts.sort;
    if (sort === 'desc') data.sort(function (a, b) { return b.value - a.value; });
    else if (sort === 'asc') data.sort(function (a, b) { return a.value - b.value; });
    else if (sort === 'abs') data.sort(function (a, b) { return Math.abs(b.value) - Math.abs(a.value); });
    var baseFmt = fmtFn(opts.format), fmt = opts.signed ? signed(baseFmt) : baseFmt, n = data.length;
    var vals = data.map(function (d) { return d.value; }), vmin = Math.min(0, Math.min.apply(null, vals)), vmax = Math.max(0, Math.max.apply(null, vals));
    var colorOf = function (d) { return d.color || (opts.signed ? (d.value >= 0 ? POS : NEG) : (opts.color || color(0))); };
    var label = lead(opts) + n + ' bars' + (opts.unit ? ' in ' + opts.unit : '') + '. ' + summaryList(data.map(function (d) { return d.label + ' ' + fmt(d.value); }), 5) + '.';
    var tbl = { caption: (opts.title || 'Bar chart') + ' data' + (opts.unit ? ' (' + opts.unit + ')' : ''), head: [opts.categoryLabel || 'Item', opts.unit ? 'Value (' + opts.unit + ')' : 'Value'],
      rows: data.map(function (d) { return [d.label, fmt(d.value)]; }) };

    return shell(el, {
      type: kind || 'bar', title: opts.title, label: label, table: tbl, tableOpen: opts.tableOpen,
      legend: opts.signed ? [{ label: 'Increase (+)', color: POS }, { label: 'Decrease (−)', color: NEG }] : null,
      draw: function (W, api) {
        var vertical = opts.orientation === 'vertical', showVals = opts.valueLabels !== false, svg, marks = [];
        if (vertical && W / n < 44) vertical = false;
        function mk(d, shape) {
          shape.setAttribute('class', 'chart__mark'); shape.setAttribute('tabindex', '0');
          shape.setAttribute('aria-label', d.label + ': ' + fmt(d.value) + (opts.unit ? ' ' + opts.unit : '')); marks.push(shape);
        }
        if (!vertical) {
          var rowH = 34, bt = 22, top = opts.unit ? 22 : 8, bottom = showVals ? 6 : 24, H = top + n * rowH + bottom;
          var left = Math.min(Math.ceil(maxW(data.map(function (d) { return d.label; }), 12)) + 16, W * 0.42);
          var vlw = showVals ? maxW(data.map(function (d) { return fmt(d.value); }), 12, 600) + 10 : 0;
          var labX = left;
          if (vmin < 0) left = Math.min(left + vlw, W * 0.6);
          var right = vlw + 8, pw = Math.max(40, W - left - right);
          var ns = niceScale(vmin, vmax, 4), X = lin(ns.min, ns.max, left, left + pw);
          svg = svgRoot(W, H);
          if (opts.unit) text(svg, 0, 12, opts.unit, 'chart__axis-title');
          if (!showVals) { var ax = axisFmt(opts.format, ns); ns.ticks.forEach(function (t) { s('line', { x1: X(t), x2: X(t), y1: top, y2: H - bottom, class: 'chart__grid' }, svg); text(svg, X(t), H - 8, ax(t), 'chart__tick', 'middle'); }); }
          data.forEach(function (d, i) {
            var y = top + i * rowH + (rowH - bt) / 2, x0 = X(0), x1 = X(d.value);
            text(svg, labX - 8, y + bt / 2 + 4, trunc(d.label, labX - 12, 12), 'chart__label', 'end');
            mk(d, s('path', { d: barPath(Math.min(x0, x1), y, Math.max(2, Math.abs(x1 - x0)), bt, d.value >= 0 ? 'right' : 'left', 4), fill: colorOf(d) }, svg));
            if (showVals) text(svg, d.value >= 0 ? x1 + 6 : x1 - 6, y + bt / 2 + 4, fmt(d.value), 'chart__value', d.value >= 0 ? 'start' : 'end');
          });
          s('line', { x1: X(0), x2: X(0), y1: top, y2: H - bottom, class: 'chart__axis' }, svg);
        } else {
          var top2 = (opts.unit ? 22 : 10) + (showVals ? 14 : 0), bot = 40, H2 = Math.max(240, Math.min(340, Math.round(W * 0.45)));
          var ns2 = niceScale(vmin, vmax, 5), af = axisFmt(opts.format, ns2);
          var left2 = Math.ceil(maxW(ns2.ticks.map(af), 12)) + 12, pw2 = W - left2 - 8, ph = H2 - top2 - bot, slot = pw2 / n, bw = Math.min(24, slot * 0.6);
          var Y = lin(ns2.min, ns2.max, top2 + ph, top2);
          svg = svgRoot(W, H2);
          if (opts.unit) text(svg, 0, 12, opts.unit, 'chart__axis-title');
          ns2.ticks.forEach(function (t) { s('line', { x1: left2, x2: left2 + pw2, y1: Y(t), y2: Y(t), class: t === 0 ? 'chart__axis' : 'chart__grid' }, svg); text(svg, left2 - 8, Y(t) + 4, af(t), 'chart__tick', 'end'); });
          data.forEach(function (d, i) {
            var cx = left2 + slot * (i + 0.5), y0 = Y(0), y1 = Y(d.value);
            mk(d, s('path', { d: barPath(cx - bw / 2, Math.min(y0, y1), bw, Math.max(2, Math.abs(y1 - y0)), d.value >= 0 ? 'up' : 'down', 4), fill: colorOf(d) }, svg));
            if (showVals && tw(fmt(d.value), 12, 600) <= slot + 6) text(svg, cx, d.value >= 0 ? y1 - 5 : y1 + 14, fmt(d.value), 'chart__value', 'middle');
            text(svg, cx, top2 + ph + 16, trunc(d.label, slot - 4, 12), 'chart__label', 'middle');
          });
        }
        rove(marks, {
          onActive: function (i, m, via, e) {
            highlight(marks, m); var a = pt(e, api, m), d = data[i];
            api.showTip({ title: opts.title, rows: [{ label: d.label, value: fmt(d.value) + (opts.unit ? ' ' + opts.unit : ''), color: colorOf(d) }] }, a[0], a[1]);
            if (via === 'focus') api.announce(m.getAttribute('aria-label'));
          },
          onLeave: function (i, m) { m.classList.remove('is-active'); api.hideTip(); }
        });
        return { svg: svg, notes: [] };
      }
    });
  }

  /* =====================================================================
     STACKED  Charts.stacked(el, {categories:[...], series:[{name, values:[...]}]}, opts)
     opts: orientation 'horizontal'(default)|'vertical', normalize (each stack drawn to 100%; the table keeps raw values),
           format, unit, title, label, categoryLabel. Up to 5 parts recommended; more than 5 opens the table by default.
     ===================================================================== */
  function stacked(el, data, opts) {
    opts = opts || {};
    var cats = (data && data.categories) || [], ser = (data && data.series) || [], n = cats.length;
    if (!n || !ser.length) return emptyChart(el, opts);
    var fmt = fmtFn(opts.format), many = ser.length > 5, colors = ser.map(function (x, i) { return x.color || color(i); });
    var totals = cats.map(function (_, i) { return ser.reduce(function (a, sr) { return a + (sr.values[i] || 0); }, 0); }); /* axis scale only, never displayed */
    var label = lead(opts) + 'Stacked bars for ' + n + ' categories with ' + ser.length + ' parts' + (opts.normalize ? ', each scaled to 100 percent' : '') + '. ' +
      summaryList(cats.map(function (c, i) { return c + ': ' + ser.map(function (sr) { return sr.name + ' ' + show(fmt, sr.values[i]); }).join(', '); }), 4) + '.';
    var tbl = { caption: (opts.title || 'Stacked bar chart') + ' data' + (opts.unit ? ' (' + opts.unit + ')' : ''), head: [opts.categoryLabel || 'Category'].concat(ser.map(function (x) { return x.name; })),
      rows: cats.map(function (c, i) { return [c].concat(ser.map(function (sr) { return show(fmt, sr.values[i]); })); }) };
    return shell(el, {
      type: 'stacked', title: opts.title, label: label, table: tbl, tableOpen: many || opts.tableOpen,
      legend: ser.map(function (x, i) { return { label: x.name, color: colors[i] }; }),
      draw: function (W, api) {
        var vertical = opts.orientation === 'vertical', marks = [], meta = [], GAP = 2, svg;
        var ns = niceScale(0, opts.normalize ? 1 : Math.max.apply(null, totals), 5);
        var tickF = opts.normalize ? function (v) { return NF(0, 0).format(v * 100) + '%'; } : axisFmt(opts.format, ns);
        function lastNonZero(ci) { for (var k = ser.length - 1; k >= 0; k--) if (ser[k].values[ci]) return k; return -1; }
        function seg(ci, si, x, y, w, hh, last, dir) {
          var v = ser[si].values[ci]; if (!v) return;
          var shape = last ? s('path', { d: barPath(x, y, w, hh, dir, 4), fill: colors[si] }, svg) : s('rect', { x: x, y: y, width: w, height: hh, fill: colors[si] }, svg);
          shape.setAttribute('class', 'chart__mark'); shape.setAttribute('tabindex', '0');
          shape.setAttribute('aria-label', cats[ci] + ', ' + ser[si].name + ': ' + fmt(v) + (opts.unit ? ' ' + opts.unit : ''));
          marks.push(shape); meta.push({ ci: ci, si: si, v: v });
          cellLabel(svg, x + w / 2, y + hh / 2, fmt(v), colors[si], vertical ? (hh >= 16 ? w : 0) : w);
        }
        function scaleOf(ci) { return opts.normalize && totals[ci] ? 1 / totals[ci] : 1; }
        if (!vertical) {
          var left = Math.min(Math.ceil(maxW(cats, 12)) + 16, W * 0.35), top = opts.unit || opts.normalize ? 22 : 8, rowH = 36, bt = 24, bottom = 26, H = top + n * rowH + bottom, pw = W - left - 12, X = lin(0, ns.max, left, left + pw);
          svg = svgRoot(W, H); if (opts.unit || opts.normalize) text(svg, 0, 12, opts.normalize ? 'Share of each bar' : opts.unit, 'chart__axis-title');
          ns.ticks.forEach(function (t) { s('line', { x1: X(t), x2: X(t), y1: top, y2: H - bottom, class: 'chart__grid' }, svg); text(svg, X(t), H - 8, tickF(t), 'chart__tick', 'middle'); });
          cats.forEach(function (c, ci) {
            var y = top + ci * rowH + (rowH - bt) / 2, acc = 0, ln = lastNonZero(ci), sc = scaleOf(ci);
            text(svg, left - 8, y + bt / 2 + 4, trunc(c, left - 12, 12), 'chart__label', 'end');
            ser.forEach(function (sr, si) {
              var v = (sr.values[ci] || 0) * sc, x0 = X(acc), x1 = X(acc + v); acc += v;
              if (v > 0) seg(ci, si, x0, y, Math.max(1, x1 - x0 - (si === ln ? 0 : GAP)), bt, si === ln, 'right');
            });
          });
          s('line', { x1: X(0), x2: X(0), y1: top, y2: H - bottom, class: 'chart__axis' }, svg);
        } else {
          var top2 = opts.unit || opts.normalize ? 22 : 8, bot = 40, H2 = Math.max(260, Math.min(340, Math.round(W * 0.45))), left2 = Math.ceil(maxW(ns.ticks.map(tickF), 12)) + 12;
          var pw2 = W - left2 - 8, ph = H2 - top2 - bot, slot = pw2 / n, bw = Math.min(40, slot * 0.6), Y = lin(0, ns.max, top2 + ph, top2);
          svg = svgRoot(W, H2); if (opts.unit || opts.normalize) text(svg, 0, 12, opts.normalize ? 'Share of each bar' : opts.unit, 'chart__axis-title');
          ns.ticks.forEach(function (t) { s('line', { x1: left2, x2: left2 + pw2, y1: Y(t), y2: Y(t), class: t === 0 ? 'chart__axis' : 'chart__grid' }, svg); text(svg, left2 - 8, Y(t) + 4, tickF(t), 'chart__tick', 'end'); });
          cats.forEach(function (c, ci) {
            var cx = left2 + slot * (ci + 0.5), acc = 0, ln = lastNonZero(ci), sc = scaleOf(ci);
            ser.forEach(function (sr, si) {
              var v = (sr.values[ci] || 0) * sc, yb = Y(acc), yt = Y(acc + v); acc += v;
              if (v > 0) seg(ci, si, cx - bw / 2, yt, bw, Math.max(1, yb - yt - (si === 0 ? 0 : GAP)), si === ln, 'up');
            });
            text(svg, cx, top2 + ph + 16, trunc(c, slot - 4, 12), 'chart__label', 'middle');
          });
        }
        rove(marks, {
          onActive: function (i, m, via, e) {
            highlight(marks, m); var a = pt(e, api, m), d = meta[i];
            api.showTip({ title: cats[d.ci], rows: [{ label: ser[d.si].name, value: fmt(d.v) + (opts.unit ? ' ' + opts.unit : ''), color: colors[d.si] }] }, a[0], a[1]);
            if (via === 'focus') api.announce(m.getAttribute('aria-label'));
          },
          onLeave: function (i, m) { m.classList.remove('is-active'); api.hideTip(); }
        });
        return { svg: svg, notes: opts.normalize ? ['Each bar is scaled to 100 percent for display; the data table shows the original values.'] : [] };
      }
    });
  }

  /* =====================================================================
     HEATMAP  Charts.heatmap(el, matrix, opts)   matrix[row][col] (null = no data)
     opts: rows:[labels], cols:[labels], rowTitle, colTitle, format, scale 'sequential'(default)|'diverging', min, max, title, label
     ===================================================================== */
  function heatmap(el, matrix, opts) {
    opts = opts || {}; var R = (matrix || []).length, C = R ? matrix[0].length : 0;
    if (!R || !C) return emptyChart(el, opts);
    var rows = opts.rows || matrix.map(function (_, i) { return 'Row ' + (i + 1); }), cols = opts.cols || matrix[0].map(function (_, i) { return 'Col ' + (i + 1); });
    var fmt = fmtFn(opts.format), div = opts.scale === 'diverging', pal = div ? DIV : SEQ, B = pal.length, flat = [];
    matrix.forEach(function (r) { r.forEach(function (v) { if (v !== null && v !== undefined && isFinite(v)) flat.push(v); }); });
    var mn = opts.min !== undefined ? opts.min : Math.min.apply(null, flat), mx = opts.max !== undefined ? opts.max : Math.max.apply(null, flat);
    if (div) { var m = Math.max(Math.abs(mn), Math.abs(mx)) || 1; mn = -m; mx = m; }
    function bin(v) { return Math.max(0, Math.min(B - 1, Math.floor((v - mn) / ((mx - mn) || 1) * B))); }
    var legend = pal.map(function (c, k) { return { label: fmt(mn + k * (mx - mn) / B) + ' to ' + fmt(mn + (k + 1) * (mx - mn) / B), color: c }; });
    var label = lead(opts) + 'Heatmap of ' + R + ' rows (' + rows[0] + ' to ' + rows[R - 1] + ') by ' + C + ' columns (' + cols[0] + ' to ' + cols[C - 1] + '). Values range from ' + fmt(mn) + ' to ' + fmt(mx) + '. Darker cells mean higher values; see the data table for every value.';
    var tbl = { caption: (opts.title || 'Heatmap') + ' data', head: [opts.rowTitle || 'Row'].concat(cols), rows: rows.map(function (r, i) { return [r].concat(matrix[i].map(function (v) { return show(fmt, v); })); }) };
    return shell(el, {
      type: 'heatmap', title: opts.title, label: label, legend: legend, table: tbl, tableOpen: opts.tableOpen,
      draw: function (W, api) {
        var left = Math.min(Math.ceil(maxW(rows, 12)) + 16, 150), colLabW = maxW(cols, 12), cellMin = Math.max(44, colLabW + 6);
        var top = opts.rowTitle ? 22 : 6, bottom = 30 + (opts.colTitle ? 18 : 0), cw = Math.max((W - left - 4) / C, cellMin), ch = 30, H = top + R * ch + bottom;
        var svg = svgRoot(Math.max(W, left + cw * C + 4), H), marks = [], cells = [];
        if (opts.rowTitle) text(svg, 0, 14, opts.rowTitle, 'chart__axis-title');
        rows.forEach(function (r, i) { text(svg, left - 8, top + i * ch + ch / 2 + 4, trunc(r, left - 12, 12), 'chart__label', 'end'); });
        var cstep = Math.max(1, Math.ceil((colLabW + 6) / cw));
        cols.forEach(function (c, j) { if (j % cstep === 0) text(svg, left + j * cw + cw / 2, top + R * ch + 16, c, 'chart__tick', 'middle'); });
        if (opts.colTitle) text(svg, left + (cw * C) / 2, H - 4, opts.colTitle, 'chart__axis-title', 'middle');
        matrix.forEach(function (r, i) {
          r.forEach(function (v, j) {
            var has = v !== null && v !== undefined && isFinite(v), x = left + j * cw + 1, y = top + i * ch + 1, k = has ? bin(v) : -1;
            marks.push(s('rect', { x: x, y: y, width: cw - 2, height: ch - 2, rx: 2, fill: has ? pal[k] : 'var(--color-surface-alt)', class: 'chart__mark', tabindex: '0', 'aria-label': rows[i] + ', ' + cols[j] + ': ' + (has ? fmt(v) : 'no data') }, svg));
            cells.push([i, j, v, has]);
            if (cw - 2 >= 38) { if (has) cellLabel(svg, x + (cw - 2) / 2, y + (ch - 2) / 2, fmt(v), pal[k], cw - 2); else text(svg, x + (cw - 2) / 2, y + (ch - 2) / 2 + 4, DASH, 'chart__cell-text', 'middle', { style: 'fill:var(--color-text-muted);pointer-events:none' }); }
          });
        });
        rove(marks, {
          cols: C,
          onActive: function (idx, m, via, e) {
            highlight(marks, m); var a = pt(e, api, m), c = cells[idx];
            api.showTip({ title: rows[c[0]], rows: [{ label: cols[c[1]], value: c[3] ? fmt(c[2]) : 'no data', color: c[3] ? pal[bin(c[2])] : null }] }, a[0], a[1]);
            if (via === 'focus') api.announce(m.getAttribute('aria-label'));
          },
          onLeave: function (i, m) { m.classList.remove('is-active'); api.hideTip(); }
        });
        return { svg: svg, notes: cw - 2 < 38 ? ['Cell values are shown on hover, on keyboard focus and in the data table.'] : [] };
      }
    });
  }

  /* =====================================================================
     SPARKLINE  Charts.sparkline(el, values, {label, format, width, height, color})
     No table toggle: it lives inside KPI tiles; the aria-label states first, last, low and high.
     ===================================================================== */
  function sparkline(el, values, opts) {
    opts = opts || {}; var v = (values || []).filter(function (x) { return x !== null && x !== undefined && isFinite(x); });
    el.textContent = '';
    if (v.length < 2) return { destroy: function () {} };
    var W = opts.width || 96, H = opts.height || 32, fmt = fmtFn(opts.format), c = opts.color || color(0);
    var mn = Math.min.apply(null, v), mx = Math.max.apply(null, v), X = lin(0, v.length - 1, 4, W - 6), Y = lin(mn, mx, H - 4, 4), svg = svgRoot(W, H);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', (opts.label || 'Trend') + ': ' + v.length + ' points, from ' + fmt(v[0]) + ' to ' + fmt(v[v.length - 1]) + ', low ' + fmt(mn) + ', high ' + fmt(mx));
    s('path', { d: v.map(function (y, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ',' + Y(y).toFixed(1); }).join(''), class: 'chart__line', stroke: c }, svg);
    s('circle', { cx: X(v.length - 1), cy: Y(v[v.length - 1]), r: 4, class: 'chart__dot', fill: c }, svg);
    el.classList.add('chart--spark'); el.setAttribute('data-chart', 'sparkline'); el.appendChild(svg);
    return { destroy: function () { el.textContent = ''; } };
  }

  /* =====================================================================
     WATERFALL  Charts.waterfall(el, {start:{label,value}, steps:[{label,value}], end:{label,value}}, opts)
     Floating bars for signed steps between two totals. Both totals come from the API; the end total is never computed here.
     opts: format, unit, baseline 'zero'(default)|'data', title, label
     CONTRIBUTION  Charts.contribution(el, items, opts)   items: [{label, value}] signed shares of a change; sorted by |value|
     ===================================================================== */
  function waterfall(el, data, opts) {
    opts = opts || {}; var st = (data && data.steps) || [];
    if (!data || !data.start || !data.end || !st.length) return emptyChart(el, opts);
    var fmt = fmtFn(opts.format), sf = signed(fmt), bars = [], level = data.start.value, cropped = opts.baseline === 'data';
    bars.push({ label: data.start.label, from: 0, to: data.start.value, total: true, text: fmt(data.start.value) });
    st.forEach(function (x) { bars.push({ label: x.label, from: level, to: level + x.value, text: sf(x.value), v: x.value }); level += x.value; }); /* layout only */
    bars.push({ label: data.end.label, from: 0, to: data.end.value, total: true, text: fmt(data.end.value) });
    var n = bars.length;
    var label = lead(opts) + 'Waterfall from ' + data.start.label + ' ' + fmt(data.start.value) + ' to ' + data.end.label + ' ' + fmt(data.end.value) + ' in ' + st.length + ' steps. ' + summaryList(st.map(function (x) { return x.label + ' ' + sf(x.value); }), 5) + '.';
    var tbl = { caption: (opts.title || 'Waterfall') + ' data' + (opts.unit ? ' (' + opts.unit + ')' : ''), head: ['Step', 'Value'], rows: bars.map(function (b) { return [b.label, b.text]; }) };
    return shell(el, {
      type: 'waterfall', title: opts.title, label: label, table: tbl, tableOpen: opts.tableOpen,
      legend: [{ label: 'Total', color: TOTAL }, { label: 'Increase (+)', color: POS }, { label: 'Decrease (−)', color: NEG }],
      draw: function (W, api) {
        var lv = bars.map(function (b) { return b.total ? [b.to] : [b.from, b.to]; }).reduce(function (a, b) { return a.concat(b); }, []);
        var lo = Math.min.apply(null, cropped ? lv : lv.concat([0])), hi = Math.max.apply(null, cropped ? lv : lv.concat([0]));
        var ns = cropped ? niceScale(lo - (hi - lo) * 0.1, hi + (hi - lo) * 0.1, 5) : niceScale(Math.min(0, lo), Math.max(0, hi), 5);
        var af = axisFmt(opts.format, ns), top = (opts.unit ? 22 : 10) + 14, bot = 40, H = Math.max(260, Math.min(340, Math.round(W * 0.45)));
        var left = Math.ceil(maxW(ns.ticks.map(af), 12)) + 12, pw = W - left - 8, ph = H - top - bot, slot = pw / n, bw = Math.min(40, slot * 0.6);
        var Y = lin(ns.min, ns.max, top + ph, top), svg = svgRoot(W, H), marks = [];
        if (opts.unit) text(svg, 0, 12, opts.unit, 'chart__axis-title');
        ns.ticks.forEach(function (t) { s('line', { x1: left, x2: left + pw, y1: Y(t), y2: Y(t), class: t === ns.min || t === 0 ? 'chart__axis' : 'chart__grid' }, svg); text(svg, left - 8, Y(t) + 4, af(t), 'chart__tick', 'end'); });
        bars.forEach(function (b, i) {
          var cx = left + slot * (i + 0.5), y0 = Y(Math.max(b.from, ns.min)), y1 = Y(b.to), up = b.to >= b.from, topY = Math.min(y0, y1), hh = Math.max(2, Math.abs(y1 - y0));
          if (i > 0) { var cy = Y(b.total ? b.to : b.from); s('line', { x1: left + slot * (i - 0.5) + bw / 2, x2: cx - bw / 2, y1: cy, y2: cy, class: 'chart__connector' }, svg); }
          marks.push(s('path', { d: barPath(cx - bw / 2, topY, bw, hh, b.total || up ? 'up' : 'down', 4), fill: b.total ? TOTAL : up ? POS : NEG, class: 'chart__mark', tabindex: '0', 'aria-label': b.label + ': ' + b.text + (opts.unit ? ' ' + opts.unit : '') }, svg));
          text(svg, cx, topY - 5, b.text, 'chart__value', 'middle');
          text(svg, cx, top + ph + 16, trunc(b.label, slot - 4, 12), 'chart__label', 'middle');
        });
        rove(marks, {
          onActive: function (i, m, via, e) {
            highlight(marks, m); var a = pt(e, api, m);
            api.showTip({ title: opts.title, rows: [{ label: bars[i].label, value: bars[i].text + (opts.unit ? ' ' + opts.unit : ''), color: bars[i].total ? TOTAL : bars[i].v >= 0 ? POS : NEG }] }, a[0], a[1]);
            if (via === 'focus') api.announce(m.getAttribute('aria-label'));
          },
          onLeave: function (i, m) { m.classList.remove('is-active'); api.hideTip(); }
        });
        return { svg: svg, notes: cropped ? ['Vertical axis does not start at zero.'] : [] };
      }
    });
  }
  function contribution(el, items, opts) {
    return bar(el, items, Object.assign({ orientation: 'horizontal', sort: 'abs', signed: true }, opts || {}), 'contribution');
  }

  /* =====================================================================
     SCATTER  Charts.scatter(el, points, opts)   points: [{x, y, label, group?}]
     opts: xLabel, yLabel, xFormat, yFormat, title, label, groups:[names] (fixes colour order), height
     24px hit area per point; keyboard: arrows walk the points sorted by x.
     ===================================================================== */
  function scatter(el, points, opts) {
    opts = opts || {}; var pts = (points || []).filter(function (p) { return p && isFinite(p.x) && isFinite(p.y); });
    if (!pts.length) return emptyChart(el, opts);
    pts = pts.slice().sort(function (a, b) { return a.x - b.x; });
    var groups = (opts.groups || []).slice(); pts.forEach(function (p) { var g = p.group || ''; if (groups.indexOf(g) < 0) groups.push(g); });
    var xf = fmtFn(opts.xFormat), yf = fmtFn(opts.yFormat), cOf = function (p) { return color(groups.indexOf(p.group || '')); };
    var xs = pts.map(function (p) { return p.x; }), ys = pts.map(function (p) { return p.y; });
    var label = lead(opts) + 'Scatter plot of ' + pts.length + ' points: ' + (opts.yLabel || 'y') + ' against ' + (opts.xLabel || 'x') + '. x ranges from ' + xf(Math.min.apply(null, xs)) + ' to ' + xf(Math.max.apply(null, xs)) +
      ', y from ' + yf(Math.min.apply(null, ys)) + ' to ' + yf(Math.max.apply(null, ys)) + '. See the data table for each point.';
    var tbl = { caption: (opts.title || 'Scatter plot') + ' data', head: ['Point', 'Group', opts.xLabel || 'x', opts.yLabel || 'y'], rows: pts.map(function (p) { return [p.label || '', p.group || DASH, xf(p.x), yf(p.y)]; }) };
    return shell(el, {
      type: 'scatter', title: opts.title, label: label, table: tbl, tableOpen: groups.length > 5 || opts.tableOpen,
      legend: groups.length > 1 ? groups.map(function (g, i) { return { label: g || 'Other', color: color(i) }; }) : null,
      draw: function (W, api) {
        var H = opts.height || Math.max(260, Math.min(380, Math.round(W * 0.55))), nx = niceScale(Math.min.apply(null, xs), Math.max.apply(null, xs), 5), ny = niceScale(Math.min.apply(null, ys), Math.max.apply(null, ys), 5);
        var yaf = axisFmt(opts.yFormat, ny), xaf = axisFmt(opts.xFormat, nx);
        var left = Math.ceil(maxW(ny.ticks.map(yaf), 12)) + 12, top = opts.yLabel ? 26 : 12, bot = 28 + (opts.xLabel ? 18 : 0), pw = W - left - 14, ph = H - top - bot;
        var X = lin(nx.min, nx.max, left, left + pw), Y = lin(ny.min, ny.max, top + ph, top), svg = svgRoot(W, H), marks = [], dots = [];
        if (opts.yLabel) text(svg, 0, 12, opts.yLabel, 'chart__axis-title');
        ny.ticks.forEach(function (t) { s('line', { x1: left, x2: left + pw, y1: Y(t), y2: Y(t), class: 'chart__grid' }, svg); text(svg, left - 8, Y(t) + 4, yaf(t), 'chart__tick', 'end'); });
        var xstep = Math.max(1, Math.ceil((maxW(nx.ticks.map(xaf), 12) + 12) / (pw / Math.max(1, nx.ticks.length - 1))));
        nx.ticks.forEach(function (t, i) { s('line', { x1: X(t), x2: X(t), y1: top, y2: top + ph, class: 'chart__grid' }, svg); if (i % xstep === 0) text(svg, X(t), top + ph + 18, xaf(t), 'chart__tick', 'middle'); });
        s('line', { x1: left, x2: left + pw, y1: top + ph, y2: top + ph, class: 'chart__axis' }, svg); s('line', { x1: left, x2: left, y1: top, y2: top + ph, class: 'chart__axis' }, svg);
        if (opts.xLabel) text(svg, left + pw / 2, H - 4, opts.xLabel, 'chart__axis-title', 'middle');
        pts.forEach(function (p) { dots.push(s('circle', { cx: X(p.x), cy: Y(p.y), r: 5, class: 'chart__dot', fill: cOf(p) }, svg)); });
        pts.forEach(function (p) { marks.push(s('circle', { cx: X(p.x), cy: Y(p.y), r: 12, class: 'chart__hit', tabindex: '0', 'aria-label': (p.label || 'Point') + ': ' + (opts.xLabel || 'x') + ' ' + xf(p.x) + ', ' + (opts.yLabel || 'y') + ' ' + yf(p.y) }, svg)); });
        rove(marks, {
          onActive: function (i, m, via, e) {
            dots.forEach(function (d) { d.setAttribute('r', 5); }); dots[i].setAttribute('r', 7);
            var a = pt(e, api, dots[i]), p = pts[i];
            api.showTip({ title: p.label || 'Point', rows: [{ label: opts.xLabel || 'x', value: xf(p.x) }, { label: opts.yLabel || 'y', value: yf(p.y), color: cOf(p) }].concat(p.group ? [{ label: 'Group', value: p.group }] : []) }, a[0], a[1]);
            if (via === 'focus') api.announce(m.getAttribute('aria-label'));
          },
          onLeave: function (i) { dots[i].setAttribute('r', 5); api.hideTip(); }
        });
        return { svg: svg, notes: [] };
      }
    });
  }

  window.Charts = { line: line, bar: bar, stacked: stacked, heatmap: heatmap, sparkline: sparkline, waterfall: waterfall, contribution: contribution, scatter: scatter, formats: FORMATS, color: color };
})();
