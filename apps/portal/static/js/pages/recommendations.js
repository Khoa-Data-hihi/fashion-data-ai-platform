/* Page module: Recommendations (v0.2 layout). Offline evaluation (GET /api/reco/overview), the quality alert and a
   sample-customer view (GET /api/reco/customers, /api/reco/customer/{short id}). Only 8-character short ids exist here.
   The headline picks the model with the highest MAP@12 from the API rows and quotes the served blend; nothing is computed. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var MODEL = { popularity: 'Popularity (baseline)', age_band_popularity: 'Age-band popularity', repurchase: 'Repurchase', bought_together: 'Bought together', blend: 'Blend' };
  var BREAK = { '': 'Overall', age_band: 'Age band', activity_level: 'Activity level', customer_type: 'Customer type' };
  var REASON = {
    repurchase: ['Repurchase', 'The customer’s own earlier articles, recent ones weighted higher.'],
    bought_together: ['Bought together', 'Articles often bought together with the customer’s articles.'],
    age_band_popularity: ['Age-band popularity', 'Best sellers among customers of the same age band.'],
    popularity: ['Popularity', 'Best sellers overall, the same for everyone.']
  };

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
  function name(m) { return MODEL[m] || nice(m); }
  /* data values such as "active_light" or "ACTIVE" are shown in sentence case */
  function nice(v) { v = String(v === null || v === undefined ? '' : v).replace(/_/g, ' '); return v === v.toUpperCase() ? v.charAt(0) + v.slice(1).toLowerCase() : v.charAt(0).toUpperCase() + v.slice(1); }

  /* ---------- evaluation ---------- */
  function renderEvaluation(ctx, host, res) {
    var UI = ctx.UI, h = UI.h, d = res.data;
    if (!d.models || !d.models.length) { UI.replace(host, UI.empty('No evaluation run', 'The recommendation evaluation has not been run yet.')); return; }
    var by = '', segment = '';
    var ev = d.evaluation || {}, a10 = d.a10 || {};
    var mlabel = {};
    (d.metrics || []).forEach(function (m) { mlabel[m.id] = m.label; });
    function ml(id, fallback) { return mlabel[id] || fallback; }
    var MAP = ml('map_at_12', 'MAP@12');
    var f4 = function (v) { return UI.fmt.number(v, 4); }, pct = function (v) { return v === null || v === undefined ? UI.fmt.nil : UI.fmt.number(v * 100, 1) + '%'; };
    var lift = function (v) { return v === null || v === undefined ? UI.fmt.nil : UI.fmt.number(v, 2) + '×'; };
    var windowText = ev.window_start + ' to ' + ev.window_end;

    /* highest MAP@12 row of the overall table, read from the API values */
    var best = d.models.slice().sort(function (a, b) { return b.metrics.map_at_12 - a.metrics.map_at_12; })[0];
    var blend = d.models.filter(function (m) { return m.model === 'blend'; })[0];
    var pop = d.models.filter(function (m) { return m.model === 'popularity'; })[0];
    var text = name(best.model) + ' had the highest ' + MAP + ' in the test week (' + f4(best.metrics.map_at_12) + ', ' + lift(best.metrics.lift_vs_popularity_map) + ' the popularity baseline)';
    if (blend && blend !== best) text += '; the blend that customers are shown scored ' + f4(blend.metrics.map_at_12) + ' (' + lift(blend.metrics.lift_vs_popularity_map) + ')';
    ctx.setHeadline(text + '.');

    var fired = !!a10.fired, below = a10.segments_below_popularity;
    var offline = 'Measured offline on one past week: small differences are noise.';
    var row = h('div', { class: 'kpi-row' },
      blend ? UI.kpiTile({ label: MAP + ', blend shown to customers', value: f4(blend.metrics.map_at_12),
        delta: { text: (blend.metrics.lift_vs_popularity_map >= 1 ? '▲ ' : '▼ ') + lift(blend.metrics.lift_vs_popularity_map) + ' the baseline', tone: blend.metrics.lift_vs_popularity_map >= 1 ? 'good' : 'bad' },
        compare: pop ? '(popularity ' + f4(pop.metrics.map_at_12) + ')' : '', period: 'Test week ' + windowText, caveats: [{ text: 'offline, one past week' }] }) : null,
      UI.kpiTile({ label: 'Highest ' + MAP, value: f4(best.metrics.map_at_12), period: name(best.model) + ', test week ' + windowText }),
      UI.kpiTile({ label: 'Segments where the blend trails popularity', value: below === undefined ? UI.fmt.nil : UI.fmt.number(below), period: 'Quality alert ' + (fired ? 'firing' : 'not firing') }),
      UI.kpiTile({ label: ml('customers_evaluated', 'Customers evaluated'), value: UI.fmt.number((pop || best).metrics.customers_evaluated), period: 'Bought in the test week' }));

    var honest = h('section', { class: 'chart-card', 'aria-label': 'How far to trust these numbers' },
      h('h2', { class: 'chart-card__title', text: 'How far to trust these numbers' }),
      h('p', { class: 'chart-card__takeaway', text: d.caveat || offline }),
      h('p', { class: 'chart-card__sub', text: 'The models learn from data up to ' + ev.cutoff_date + ' and are checked against purchases from ' + windowText + '. They are simple baselines such as best sellers and repeat purchases.' }));

    var alert = h('section', { class: 'chart-card alert-summary', 'aria-label': 'Quality alert', 'data-a10': fired ? 'fired' : 'ok' },
      h('h2', { class: 'chart-card__title', text: 'Quality alert: ' + (fired ? '⚠ firing' : '✓ not firing') }),
      h('p', { class: 'chart-card__takeaway', text: 'Blend ' + f4(a10.blend_map_at_12) + ' against popularity ' + f4(a10.popularity_map_at_12) + '. Segments where the blend is below popularity: ' + below + '.' }),
      (a10.evidence && a10.evidence.length) ? h('ul', { class: 'pa-list' }, a10.evidence.map(function (e) {
        return h('li', { text: (BREAK[e.breakdown] || nice(e.breakdown)) + ' ' + nice(e.segment) + ': ' + MAP + ' ' + f4(e.map_at_12) + ' (' + lift(e.lift_vs_popularity_map) + ' popularity, ' + UI.fmt.number(e.customers) + ' customers)' });
      })) : null,
      UI.action({ href: '#/alerts', text: fired ? 'Review open alerts' : 'See the alert rules' }));

    var out = h('div', { class: 'page-body__content' }), tableHost = h('div');
    var bySel = h('select', { id: 'reco-by', onchange: function () { by = bySel.value; segment = ''; draw(); } },
      [''].concat((d.breakdowns || []).map(function (b) { return b.id; })).map(function (k) { return h('option', { value: k }, BREAK[k] || nice(k)); }));
    var segSel = h('select', { id: 'reco-segment', onchange: function () { segment = segSel.value; draw(); } });
    var segField = h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'reco-segment', text: 'Segment for the lift bars' }), segSel);

    function draw() {
      var rows, segs = [];
      if (!by) rows = d.models.map(function (m) { return Object.assign({ model: m.model, segment: 'All' }, m.metrics); });
      else {
        var b = d.breakdowns.filter(function (x) { return x.id === by; })[0];
        rows = b.rows.map(function (r) { return Object.assign({ model: r.model, segment: r.segment }, r.metrics); });
        rows.forEach(function (r) { if (segs.indexOf(r.segment) < 0) segs.push(r.segment); });
        if (segs.indexOf(segment) < 0) segment = segs[0];
      }
      segField.hidden = !by;
      UI.replace(segSel, segs.map(function (s) { return h('option', { value: s, selected: s === segment }, nice(s)); }));
      var cols = [{ key: 'model', label: 'Model', format: function (v) { return name(v); } }];
      if (by) cols.push({ key: 'segment', label: BREAK[by] || nice(by), format: function (v) { return nice(v); } });
      cols = cols.concat([
        { key: 'map_at_12', label: MAP, num: true, format: f4 },
        { key: 'recall_at_12', label: ml('recall_at_12', 'Recall@12'), num: true, format: f4 },
        { key: 'coverage', label: ml('coverage', 'Coverage'), num: true, format: pct },
        { key: 'repurchase_share', label: ml('repurchase_share', 'Repurchase share'), num: true, format: pct },
        { key: 'lift_vs_popularity_map', label: ml('lift_vs_popularity_map', 'Lift vs popularity'), num: true, format: lift },
        { key: 'customers_evaluated', label: ml('customers_evaluated', 'Customers evaluated'), num: true, format: function (v) { return UI.fmt.number(v); } }
      ]);
      var table = UI.table({ caption: 'Model quality, ' + (by ? 'by ' + BREAK[by].toLowerCase() : 'overall') + ' (offline, test week ' + windowText + ')', columns: cols, rows: rows });
      table.setAttribute('data-eval-table', '1');
      UI.replace(tableHost, focusable(table, 'Model quality table'));

      /* lift bars: widths are layout only; the baseline sits at lift 1.0 */
      var shown = rows.filter(function (r) { return !by || r.segment === segment; });
      var max = Math.max.apply(null, shown.map(function (r) { return r.lift_vs_popularity_map || 0; }).concat([1])) * 1.1;
      var top = null;
      shown.forEach(function (r) { if (r.model !== 'popularity' && r.lift_vs_popularity_map !== null && r.lift_vs_popularity_map !== undefined && (!top || r.lift_vs_popularity_map > top.lift_vs_popularity_map)) top = r; });
      var who = by ? BREAK[by].toLowerCase() + ' ' + nice(segment) : 'all customers';
      var title = 'Lift over popularity, ' + who;
      var card = UI.chartCard({ title: title,
        takeaway: top ? name(top.model) + ' does best here, at ' + lift(top.lift_vs_popularity_map) + (top.lift_vs_popularity_map >= 1 ? ' the baseline.' : ' the baseline: no model beats popularity.') : null,
        sub: 'Based on ' + MAP + '. The dark line is 1.00×, the popularity baseline; a bar past the line beats popularity.',
        note: offline });
      var label = title + '. ' + shown.map(function (r) { return name(r.model) + ' ' + lift(r.lift_vs_popularity_map); }).join(', ') + '. Baseline 1.00×. The same values are in the model quality table.';
      card.body.appendChild(h('div', { class: 'pa-bars', role: 'img', 'aria-label': label }, shown.map(function (r) {
        var v = r.lift_vs_popularity_map, has = v !== null && v !== undefined, base = r.model === 'popularity';
        var cls = !has || base ? '' : v >= 1 ? ' pa-bar-row--win' : ' pa-bar-row--lose';
        var word = !has ? '' : base ? ' baseline' : v >= 1 ? ' above' : ' below';
        return h('div', { class: 'pa-bar-row' + cls }, h('span', { text: name(r.model) }),
          h('span', { class: 'pa-bar-row__track' }, has ? h('span', { class: 'pa-bar-row__fill', style: 'width:' + (v / max * 100) + '%' }) : null,
            h('span', { class: 'pa-bar-row__base', style: 'left:' + (1 / max * 100) + '%' })),
          h('span', { class: 'pa-bar-row__val' }, lift(v), h('span', { class: 'pa-lift-note', text: word })));
      })));
      UI.replace(out, card.card);
    }

    UI.replace(host,
      row,
      h('form', { class: 'pa-filters', 'aria-label': 'Evaluation breakdown', onsubmit: function (e) { e.preventDefault(); } },
        h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'reco-by', text: 'Break down by' }), bySel), segField),
      h('div', { class: 'grid-main' }, out, h('div', { class: 'side-stack' }, honest, alert)),
      UI.details({ summary: 'Model quality table' }, tableHost),
      UI.details({ summary: 'What the measures and models mean' },
        h('p', { class: 'prose', text: MAP + ' and ' + ml('recall_at_12', 'Recall@12') + ': how well the 12 suggestions match what was bought in the test week (higher is better). Coverage: share of articles that get recommended to anyone. Repurchase share: share of suggestions the customer had already bought.' }),
        h('ul', { class: 'pa-list' }, d.models.map(function (m) { return h('li', null, h('strong', { text: name(m.model) + ': ' }), m.description); }))));
    draw();
  }

  /* ---------- one customer ---------- */
  function renderCustomer(ctx, host, res) {
    var UI = ctx.UI, h = UI.h, d = res.data, a = d.attributes || {}, p = d.purchases || {}, fl = d.flags || {}, rec = d.recommendations || {};
    function stat(label, value, sub) {
      return h('div', { class: 'pa-stat' }, h('div', { class: 'pa-stat__label', text: label }),
        h('div', { class: 'pa-stat__value', text: value === null || value === undefined || value === '' ? UI.fmt.nil : String(value) }), sub ? h('div', { class: 'pa-stat__sub' }, sub) : null);
    }
    var topIdx = ((d.top || {}).top_index_groups || []).map(function (t) { return t.value + ' (' + UI.fmt.percent(t.sales_share) + ' of sales)'; }).join(', ');
    var status = fl.is_lapsed ? 'Lapsed' : fl.is_active ? 'Active' : 'Not active';
    var statusSub = fl.is_lapsed ? 'no purchase in ' + fl.lapsed_window_days + ' days' : 'active means a purchase in the last ' + fl.active_window_days + ' days';
    var profile = h('section', { class: 'chart-card', 'aria-label': 'Customer profile' },
      h('h3', { class: 'chart-card__title', text: 'Customer ' + d.customer + ' (short id)' }),
      h('div', { class: 'pa-stat-grid chart-card__body' },
        stat('Age band', a.age_band), stat('Club status', a.club_member_status ? nice(a.club_member_status) : ''), stat('Fashion news', a.fashion_news_frequency ? nice(a.fashion_news_frequency) : ''),
        stat('Visits', UI.fmt.number(p.visits), UI.fmt.number(p.lines) + ' items'),
        stat('Sales', UI.fmt.number(p.sales, 3), 'price index'),
        stat('Last purchase', p.last_purchase_date, p.days_since_last_purchase + ' days before the data date; first ' + p.first_purchase_date),
        stat('Preferred channel', d.preferred_channel ? nice(d.preferred_channel) : '', UI.caveatChip('', 'channel mapping assumed, not confirmed')),
        stat('Status', status, statusSub)),
      topIdx ? h('p', { class: 'chart-card__note', text: 'Buys mostly from: ' + topIdx + '.' }) : null);
    var items = rec.items || [];
    var list = items.length ? h('ol', { class: 'pa-cards pa-cards--list', 'aria-label': 'Recommendations in rank order' }, items.map(function (i) {
      var r = REASON[i.reason] || [nice(i.reason), i.reason_detail];
      return h('li', { class: 'pa-card', 'data-rank': i.rank },
        h('p', { class: 'pa-card__meta', text: 'Rank ' + i.rank }),
        h('h4', { class: 'pa-card__title', text: i.product_name }),
        h('p', { class: 'pa-card__meta', text: [i.index_group, i.product_group, i.product_type].filter(Boolean).join(' › ') }),
        h('p', { class: 'pa-card__meta', text: 'Colour: ' + i.colour_group + (i.department ? ', ' + i.department : '') }),
        h('p', { class: 'pa-card__id', text: 'Article ' + i.article_id }),
        h('div', { class: 'pa-card__actions' }, h('span', { class: 'pa-reason', title: i.reason_detail || r[1], text: 'Why: ' + r[0] })));
    })) : UI.empty('No recommendations', 'This customer has no list yet.');
    UI.replace(host, profile,
      h('h3', { class: 'chart-card__title', text: items.length + ' recommendations from the ' + name(rec.model).toLowerCase() }),
      UI.details({ summary: 'Why these? What each label means' },
        h('ul', { class: 'pa-legend-list' }, Object.keys(REASON).map(function (k) { return h('li', null, h('span', { class: 'pa-reason', text: REASON[k][0] }), ' ' + REASON[k][1]); }))),
      list);
  }

  window.Pages['recommendations'] = {
    title: 'Recommendations',
    purpose: 'How well the simple recommenders do against past purchases, and what one sample customer would be shown.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h, seq = 0;
      var evalHost = h('div', { class: 'page-body__content' }), picker = h('div'), view = h('div', { class: 'page-body__content', 'aria-live': 'polite' });
      var first = null, notes = [];
      function addMeta(meta) {
        meta = meta || {};
        if (!first) first = meta;
        (meta.caveats || []).forEach(function (c) { if (notes.indexOf(c) < 0) notes.push(c); });
        ctx.setMeta(Object.assign({}, first, { caveats: notes.slice() }));
      }
      UI.replace(el, evalHost, h('h2', { class: 'pa-section-title', text: 'Look at one customer' }),
        h('p', { class: 'pa-lead', text: 'Pick one of the sample customers. They are shown by the first 8 characters of their id only.' }), picker, view,
        UI.footnote({ priceIndex: true, text: 'Measures: MAP@12, recall@12, coverage, repurchase share and lift over popularity, all offline.' }));

      section(ctx, evalHost, '/api/reco/overview', function (r) { addMeta(r.meta); renderEvaluation(ctx, evalHost, r); });

      function pick(id, userAction) {
        var mine = ++seq;
        Array.prototype.forEach.call(picker.querySelectorAll('button[data-customer]'), function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-customer') === id ? 'true' : 'false'); });
        if (userAction) history.replaceState(null, '', '#/recommendations?customer=' + encodeURIComponent(id));
        UI.replace(view, UI.skeleton(4));
        ctx.Api.get('/api/reco/customer/' + encodeURIComponent(id)).then(function (r) {
          if (mine !== seq || !ctx.isCurrent()) return;
          addMeta(r.meta);
          renderCustomer(ctx, view, r);
        }, function (err) { if (mine === seq && ctx.isCurrent()) UI.replace(view, UI.error(err, function () { pick(id); })); });
      }

      section(ctx, picker, '/api/reco/customers', function (r) {
        var list = r.data.customers || [];
        if (!list.length) { UI.replace(picker, UI.empty('No sample customers', 'No customer has a list yet.')); return; }
        UI.replace(picker, h('div', { class: 'pa-picker', role: 'group', 'aria-label': 'Sample customers' }, list.map(function (c) {
          return h('button', { type: 'button', class: 'pa-pick', 'data-customer': c.customer, 'aria-pressed': 'false', onclick: function () { pick(c.customer, true); } },
            h('span', { class: 'pa-pick__id', text: c.customer }), h('span', { class: 'pa-pick__sub', text: 'Age ' + c.age_band + ', ' + c.visits + ' visits' }));
        })));
        var wanted = (ctx.params || {}).customer;
        pick(list.some(function (c) { return c.customer === wanted; }) ? wanted : list[0].customer);
      });
    }
  };
})();
