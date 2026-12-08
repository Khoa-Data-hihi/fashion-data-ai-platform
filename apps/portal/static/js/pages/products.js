/* Page module: Products (v0.2 layout). Concentration and articles sold, lifecycle curves, top articles, description search.
   Endpoints: /api/products/{concentration,lifecycle,top,filters,search,similar/{id}}. Article ids are text (leading zero kept).
   The headline and tiles read the latest complete month from the API series and pick the month with the highest
   concentration; no number is calculated here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var FILTERS = [['index_group', 'Index group'], ['product_group', 'Product group'], ['product_type', 'Product type'], ['colour_group', 'Colour']];
  var SLOW_MS = 90000;

  /* wide tables scroll inside their box: make the box reachable by keyboard */
  function focusable(wrap, label) { wrap.setAttribute('tabindex', '0'); wrap.setAttribute('role', 'region'); wrap.setAttribute('aria-label', label); return wrap; }
  function section(ctx, host, path, render) {
    var UI = ctx.UI;
    function run(fresh) {
      UI.replace(host, UI.skeleton(3));
      return ctx.Api.get(path, null, { fresh: fresh }).then(function (r) { if (ctx.isCurrent()) render(r); },
        function (err) { if (ctx.isCurrent()) UI.replace(host, UI.error(err, function () { run(true); })); });
    }
    return run(false);
  }
  /* fixed one decimal so a column of shares lines up ("1.0%", not "1%") */
  function pct1(UI, v) { return v === null || v === undefined ? UI.fmt.nil : UI.fmt.number(v * 100, 1) + '%'; }
  function label(metrics, id, fallback) { return ((metrics || []).filter(function (m) { return m.id === id; })[0] || {}).label || fallback; }
  function inlineNotes(UI, meta) {
    var list = ((meta && meta.caveats) || []).filter(function (c) { return typeof c === 'string'; });
    return list.length ? UI.h('p', { class: 'chart-card__note', text: list.join(' ') }) : null;
  }

  /* ---------- concentration: headline, tiles, proof chart ---------- */
  function renderConcentration(ctx, host, tileHost, res) {
    var UI = ctx.UI, h = UI.h, d = res.data || {}, s = d.series || [];
    if (!s.length) { UI.replace(host, UI.empty('No months', 'There are no monthly product figures yet.')); return; }
    var conLabel = label(d.metrics, 'top1pct_concentration', 'Top 1% sales concentration');
    var soldLabel = label(d.metrics, 'articles_sold', 'Articles sold');
    var complete = s.filter(function (p) { return !p.is_partial; });
    var last = complete[complete.length - 1], prev = complete[complete.length - 2];
    var peak = null;
    complete.forEach(function (p) { if (!peak || p.top1pct_concentration > peak.top1pct_concentration) peak = p; });
    if (last) {
      ctx.setHeadline('In ' + last.period + ', the latest complete month, the top 1% of articles made ' + last.display + ' of sales across ' + UI.fmt.number(last.articles_sold) + ' articles sold' +
        (peak && peak !== last ? '; the most concentrated month was ' + peak.period + ' at ' + peak.display + '.' : ', the most concentrated month so far.'));
      var month = 'Month ' + last.period;
      tileHost.fill('con', UI.kpiTile({ label: conLabel, value: last.display, period: month,
        delta: prev ? { text: '', tone: 'neutral' } : null, compare: prev ? 'vs ' + prev.display + ' in ' + prev.period : '' }));
      tileHost.fill('sold', UI.kpiTile({ label: soldLabel, value: UI.fmt.number(last.articles_sold), period: month,
        delta: prev ? { text: '', tone: 'neutral' } : null, compare: prev ? 'vs ' + UI.fmt.number(prev.articles_sold) + ' in ' + prev.period : '' }));
      tileHost.fill('peak', UI.kpiTile({ label: 'Most concentrated month', value: peak ? peak.display : UI.fmt.nil, period: peak ? 'Month ' + peak.period + ', complete months only' : '' }));
    }
    var x = s.map(function (p) { return p.period; });
    var partial = s.filter(function (p) { return p.is_partial; }).map(function (p) { return p.period; });
    var note = partial.length ? 'Partial months, not comparable with full months: ' + partial.join(', ') + '.' : '';
    var a = UI.chartCard({ title: 'Share of sales from the top 1% of articles',
      takeaway: last ? last.display + ' in ' + last.period + (peak ? ', against a high of ' + peak.display + ' in ' + peak.period + '.' : '.') : null,
      sub: 'Monthly, share of sales (price index basis).', note: note });
    var b = UI.chartCard({ title: soldLabel, takeaway: last ? UI.fmt.number(last.articles_sold) + ' different articles sold in ' + last.period + '.' : null,
      sub: 'Monthly count of distinct articles with a sale.', note: note });
    UI.replace(host, h('div', { class: 'grid-main' }, a.card, h('div', { class: 'side-stack' }, b.card)));
    ctx.Charts.line(a.body, [{ name: 'Top 1% share', values: s.map(function (p) { return p.top1pct_concentration; }) }],
      { x: x, format: 'percent', baseline: 'zero', yLabel: 'Share of sales', title: 'Top 1% sales concentration by month' });
    ctx.Charts.line(b.body, [{ name: soldLabel, values: s.map(function (p) { return p.articles_sold; }) }],
      { x: x, format: 'int', baseline: 'zero', yLabel: 'Articles', title: 'Articles sold by month', height: 220 });
  }

  /* ---------- lifecycle ---------- */
  function renderLifecycle(ctx, host, res) {
    var UI = ctx.UI, h = UI.h, d = res.data, groups = d.index_groups || [];
    if (!groups.length) { UI.replace(host, UI.empty('No lifecycle data', 'No launches outside the left-out window.')); return; }
    var weeks = [], first = null;
    groups.forEach(function (g) {
      g.points.forEach(function (p) {
        if (weeks.indexOf(p.weeks_since_launch) < 0) weeks.push(p.weeks_since_launch);
        if (p.weeks_since_launch === 0 && (!first || p.sales_per_active_article > first.v)) first = { g: g.index_group, v: p.sales_per_active_article };
      });
    });
    weeks.sort(function (a, b) { return a - b; });
    var series = groups.map(function (g) {
      var by = {}; g.points.forEach(function (p) { by[p.weeks_since_launch] = p.sales_per_active_article; });
      return { name: g.index_group, values: weeks.map(function (w) { return by[w] === undefined ? null : by[w]; }) };
    });
    var card = UI.chartCard({ title: 'Sales per active article after launch',
      takeaway: first ? first.g + ' starts strongest, with ' + UI.fmt.number(first.v, 3) + ' per active article in the launch week.' : null,
      sub: 'Unit: ' + d.unit + '. Weeks since the launch week (0 = launch week), one line per index group.' });
    UI.replace(host, card.card,
      UI.details({ summary: 'How the lifecycle curve is built' },
        h('p', { class: 'prose', text: 'Sales per active article: the sales of all articles launched in the same week, divided by the number of those articles still on sale, pooled over every launch week and lined up by weeks since launch. Articles already on sale when the data starts are left out because their launch date is unknown.' })));
    ctx.Charts.line(card.body, series, { x: weeks.map(String), format: 'dec3', baseline: 'zero', xLabel: 'Weeks since launch', yLabel: 'Price index per active article', title: 'Lifecycle curves by index group', height: 340 });
  }

  /* ---------- top articles ---------- */
  function topSection(ctx, host, onFirst) {
    var UI = ctx.UI, h = UI.h, type = 'week', period = '', seq = 0;
    var out = h('div', { class: 'page-body__content', id: 'top-out' });
    var periods = { week: [], month: [] };
    var typeSel = h('select', { id: 'top-type', onchange: function () { type = typeSel.value; period = ''; fillPeriods(); run(); } },
      [['week', 'Week'], ['month', 'Month'], ['ltd', 'Life to date']].map(function (o) { return h('option', { value: o[0] }, o[1]); }));
    var perSel = h('select', { id: 'top-period', onchange: function () { period = perSel.value; run(); } });
    function fillPeriods() {
      UI.replace(perSel, h('option', { value: '' }, type === 'ltd' ? 'All data' : 'Latest complete'),
        (periods[type] || []).slice().reverse().map(function (p) { return h('option', { value: p, selected: p === period }, p); }));
      perSel.disabled = type === 'ltd';
    }
    fillPeriods();
    function run(fresh) {
      var mine = ++seq;
      UI.replace(out, UI.skeleton(3));
      ctx.Api.get('/api/products/top', { period_type: type, period: period, limit: 25 }, { fresh: fresh }).then(function (r) {
        if (mine !== seq || !ctx.isCurrent()) return;
        var d = r.data;
        if (onFirst) { onFirst(r); onFirst = null; }
        if (d.period_type !== 'ltd') { periods[d.period_type] = (d.periods || []).map(function (p) { return p.period; }); fillPeriods(); }
        if (!d.articles || !d.articles.length) { UI.replace(out, UI.empty('No sales', 'No articles sold in ' + (d.period || type) + '.')); return; }
        var span = d.period_start ? ' (' + d.period_start + ' to ' + d.period_end + ')' : '';
        var txt = function (k, lab) { return { key: k, label: lab }; };
        UI.replace(out, focusable(UI.table({
          caption: 'Top ' + d.articles.length + ' articles by sales, ' + (type === 'ltd' ? 'life to date' : d.period) + span + (d.is_partial ? ', a partial period' : '') + '. Select a column header to sort.',
          sort: { key: 'rank', dir: 'asc' }, rowHeader: false,
          columns: [
            { key: 'rank', label: 'Rank', num: true },
            { key: 'article_id', label: 'Article id', render: function (a) { return h('span', { class: 'pa-card__id', text: String(a.article_id) }); }, sortValue: function (a) { return String(a.article_id); } },
            txt('product_name', 'Name'), txt('index_group', 'Index group'), txt('product_type', 'Type'), txt('colour_group', 'Colour'),
            { key: 'sales', label: 'Sales (price index)', num: true, format: function (v) { return UI.fmt.number(v, 3); } },
            { key: 'units', label: 'Units', num: true, format: function (v) { return UI.fmt.number(v); } },
            { key: 'sales_share', label: 'Share of all sales', num: true, format: function (v) { return pct1(UI, v); } }
          ],
          rows: d.articles
        }), 'Top articles table'));
      }, function (err) { if (mine === seq && ctx.isCurrent()) UI.replace(out, UI.error(err, function () { run(true); })); });
    }
    UI.replace(host,
      h('form', { class: 'pa-filters', 'aria-label': 'Top articles period', onsubmit: function (e) { e.preventDefault(); } },
        h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'top-type', text: 'Period type' }), typeSel),
        h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'top-period', text: 'Period' }), perSel)),
      out);
    run();
  }

  /* ---------- search and similar ---------- */
  function searchSection(ctx, host) {
    var UI = ctx.UI, h = UI.h, seq = 0, simSeq = 0;
    var results = h('div', { class: 'page-body__content', id: 'search-results', 'aria-live': 'polite' }), similar = h('div', { class: 'page-body__content', id: 'similar-results' });
    var q = h('input', { id: 'search-q', type: 'search', maxlength: '500', placeholder: 'e.g. black summer dress', autocomplete: 'off' });
    var selects = {};
    var fields = FILTERS.map(function (f) {
      var sel = h('select', { id: 'search-' + f[0], name: f[0], disabled: true }, h('option', { value: '' }, 'Any'));
      selects[f[0]] = sel;
      return h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'search-' + f[0], text: f[1] }), sel);
    });
    function fillFilters(opts) {
      FILTERS.forEach(function (f) {
        var sel = selects[f[0]], keep = sel.value;
        if (!opts || !opts[f[0]]) return;
        UI.replace(sel, h('option', { value: '' }, 'Any'), opts[f[0]].map(function (v) { return h('option', { value: v, selected: v === keep }, v); }));
        sel.disabled = false;
      });
    }
    function loading(text) { return h('div', null, h('p', { class: 'pa-lead', text: text }), UI.skeleton(3)); }
    function card(a) {
      return h('article', { class: 'pa-card', 'data-article': String(a.article_id) },
        h('h4', { class: 'pa-card__title', text: a.product_name }),
        h('p', { class: 'pa-card__meta', text: [a.index_group, a.product_group, a.product_type].filter(Boolean).join(' › ') }),
        h('p', { class: 'pa-card__meta', text: 'Colour: ' + a.colour_group + (a.perceived_colour ? ' (' + a.perceived_colour + ')' : '') + (a.department ? ', ' + a.department : '') }),
        a.description ? h('p', { class: 'pa-card__meta', text: String(a.description) }) : null,
        h('p', { class: 'pa-card__id', text: 'Article ' + a.article_id }),
        h('div', { class: 'pa-card__actions' }, h('button', { type: 'button', class: 'btn btn--secondary', 'aria-label': 'Similar articles to ' + a.product_name + ' ' + a.article_id, onclick: function () { showSimilar(a); } }, 'Similar articles')));
    }
    function showSimilar(a) {
      var mine = ++simSeq;
      UI.replace(similar, loading('Finding articles similar to ' + a.product_name + '…'));
      similar.scrollIntoView({ block: 'nearest' });
      ctx.Api.get('/api/products/similar/' + encodeURIComponent(a.article_id), { k: 9 }, { timeout: SLOW_MS }).then(function (r) {
        if (mine !== simSeq || !ctx.isCurrent()) return;
        var head = h('h3', { class: 'chart-card__title', tabindex: '-1', text: 'Similar to ' + a.product_name + ' (' + a.article_id + ')' });
        var list = r.data.results || [];
        UI.replace(similar, head, list.length ? h('div', { class: 'pa-cards' }, list.map(card)) : UI.empty('No similar articles', 'Nothing similar was found for this article.'));
        head.focus();
      }, function (err) { if (mine === simSeq && ctx.isCurrent()) UI.replace(similar, UI.error(err, function () { showSimilar(a); })); });
    }
    function run() {
      var text = q.value.trim();
      UI.replace(similar);
      if (!text) { UI.replace(results, UI.empty('Type something to search', 'Describe the article in words, for example "warm knitted sweater".')); q.focus(); return; }
      var mine = ++seq, params = { q: text, k: 12 };
      FILTERS.forEach(function (f) { if (selects[f[0]].value) params[f[0]] = selects[f[0]].value; });
      UI.replace(results, loading('Searching… the first search can take up to a minute while search warms up.'));
      ctx.Api.get('/api/products/search', params, { timeout: SLOW_MS }).then(function (r) {
        if (mine !== seq || !ctx.isCurrent()) return;
        var d = r.data, list = d.results || [];
        fillFilters(d.filter_options);
        UI.replace(results,
          list.length ? h('p', { class: 'pa-lead', text: list.length + ' closest matches for "' + d.query + '", best first (' + UI.fmt.number(d.matching_articles) + ' articles pass the filters and are ranked).' }) : null,
          list.length ? h('div', { class: 'pa-cards' }, list.map(card)) : UI.empty('No matches', 'No article passes these filters for "' + d.query + '". Set a filter back to Any and search again.'),
          inlineNotes(UI, r.meta));
      }, function (err) { if (mine === seq && ctx.isCurrent()) UI.replace(results, UI.error(err, run)); });
    }
    UI.replace(host,
      h('p', { class: 'pa-lead', text: 'Search matches the meaning of article names and descriptions, not only exact words. There are no images.' }),
      h('form', { class: 'pa-filters', role: 'search', 'aria-label': 'Article search', onsubmit: function (e) { e.preventDefault(); run(); } },
        h('div', { class: 'filter-bar__field filter-bar__field--grow' }, h('label', { class: 'filter-bar__label', for: 'search-q', text: 'Describe an article' }), q),
        fields, h('button', { type: 'submit', class: 'btn' }, 'Search')),
      results, similar);
    /* filter values are known before the first search; if this fails, the first search fills them */
    ctx.Api.get('/api/products/filters').then(function (r) { if (ctx.isCurrent()) fillFilters(r.data.filter_options); }, function () {});
  }

  window.Pages['products'] = {
    title: 'Products',
    purpose: 'How concentrated sales are, how articles age after launch, what sells most, and finding articles.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      var con = h('div'), life = h('div', { class: 'page-body__content' }), top = h('div', { class: 'page-body__content' }), search = h('div', { class: 'page-body__content' });
      var tiles = { con: h('div', { class: 'kpi-tile' }, UI.skeleton(1)), sold: h('div', { class: 'kpi-tile' }, UI.skeleton(1)), peak: h('div', { class: 'kpi-tile' }, UI.skeleton(1)), best: h('div', { class: 'kpi-tile' }, UI.skeleton(1)) };
      /* placeholder tiles are swapped in place, so the strip keeps its four slots while the sections load */
      tiles.fill = function (k, tile) { tiles[k].replaceWith(tile); tiles[k] = tile; };
      var H = function (t) { return h('h2', { class: 'pa-section-title', text: t }); };
      /* the sections send data notes separately: show them together in the one panel */
      var first = null, notes = [];
      function addMeta(meta) {
        meta = meta || {};
        if (!first) first = meta;
        (meta.caveats || []).forEach(function (c) { if (notes.indexOf(c) < 0) notes.push(c); });
        ctx.setMeta(Object.assign({}, first, { caveats: notes.slice() }));
      }
      UI.replace(el,
        h('div', { class: 'kpi-row' }, tiles.con, tiles.sold, tiles.peak, tiles.best),
        con, H('Product lifecycle'), life, H('Top articles'), top, H('Find an article'), search,
        UI.footnote({ priceIndex: true, text: 'Articles are catalogue entries, not customers. Metrics: top 1% sales concentration and articles sold; sales and units for the top list.' }));
      section(ctx, con, '/api/products/concentration', function (r) { addMeta(r.meta); renderConcentration(ctx, con, tiles, r); });
      section(ctx, life, '/api/products/lifecycle', function (r) { addMeta(r.meta); renderLifecycle(ctx, life, r); });
      topSection(ctx, top, function (r) {
        addMeta(r.meta);
        var d = r.data || {}, a = (d.articles || [])[0];
        tiles.fill('best', a ? UI.kpiTile({ label: 'Best seller', value: a.product_name, period: 'Week ' + d.period + ', ' + pct1(UI, a.sales_share) + ' of sales' + (d.is_partial ? ' (partial week)' : '') })
          : UI.kpiTile({ label: 'Best seller', value: UI.fmt.nil, period: 'No sales in the latest week' }));
      });
      searchSection(ctx, search);
    }
  };
})();
