/* Page module: Ask AI (optional, v0.2 layout). A question in, an answer written from certified query results out.
   Headline: what it can and cannot answer. Data: GET /api/status (configured?), POST /api/ask.
   When not configured the API is never called.
   Note: the tab is hidden when not configured, but #/ask-ai still routes here and shows the not-configured panel. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var CAVEAT = 'Answers come from query results on certified metrics only; verify important numbers before you use them.';
  var SCOPE = 'it answers questions about certified metrics from read-only query results, and it cannot see individual customers, raw rows or anything outside this data';

  function headline(ctx, text) { if (ctx.setHeadline) ctx.setHeadline(text); }

  function notConfigured(UI) {
    var h = UI.h;
    return h('section', { class: 'chart-card', 'data-role': 'not-configured', 'aria-labelledby': 'ai-off' },
      h('h2', { class: 'chart-card__title', id: 'ai-off', text: 'Ask AI is not configured' }),
      h('p', { class: 'chart-card__takeaway', text: 'The rest of the portal works fully without it. Nothing is sent to any outside service.' }),
      h('p', { class: 'prose', text: 'Ask AI uses an optional language-model service, switched on with an API key. Only aggregate results (never individual rows) would be sent to it.' }),
      UI.details({ summary: 'For administrators: how to switch it on' },
        h('p', { class: 'pb-small' }, 'Set the environment variable ', h('code', { class: 'pb-mono', text: 'ANTHROPIC_API_KEY' }), ' where the portal runs, then restart the portal.')),
      UI.action({ href: '#/question-board', text: 'Ask a why question on the Question board' }));
  }

  function summaryOf(t) {
    if (t.error) return 'Failed';
    var s = t.summary || t.result_summary;
    if (s) return typeof s === 'string' ? s : JSON.stringify(s);
    return 'succeeded';
  }

  function renderAnswer(ctx, out, r) {
    var UI = ctx.UI, h = UI.h, d = r.data, tools = d.tools_called || [], u = d.usage || {};
    var st = d.status || {};
    if (r.meta) ctx.setMeta(r.meta);
    var parts = [];
    var ans = h('section', { class: 'chart-card', 'aria-labelledby': 'ai-ans' }, h('h2', { class: 'chart-card__title', id: 'ai-ans', text: 'Answer' }),
      h('p', { class: 'ai-answer', 'data-role': 'answer', text: d.answer || '(empty answer)' }));
    if (d.truncated) ans.appendChild(UI.banner({ tone: 'warning', title: 'Cut off.', text: 'The answer or a query result was truncated.' }));
    if (d.stopped && d.stopped !== 'end_turn') ans.appendChild(UI.banner({ tone: 'warning', title: 'Stopped early.', text: 'The answer may be incomplete.' }));
    if (!tools.length) ans.appendChild(UI.banner({ tone: 'warning', title: 'No query was run.', text: 'Treat this answer as unverified: it is not backed by the data.' }));
    parts.push(ans);
    if (tools.length) {
      parts.push(UI.details({ summary: 'Queries behind this answer (' + tools.length + ')' },
        h('ol', { class: 'ai-trace' }, tools.map(function (t) {
          return h('li', null, h('div', { class: 'pb-row' }, h('strong', { text: t.name }), h('span', { class: 'pb-tag ' + (t.error ? 'pb-tag--bad' : 'pb-tag--good'), text: t.error ? '✖ Error' : '✔ OK' })),
            h('div', null, 'Arguments: ', h('code', { text: JSON.stringify(t.args || {}) })),
            h('div', { class: 'pb-muted', text: 'Result: ' + summaryOf(t) }));
        }))));
    }
    parts.push(h('p', { class: 'pb-small pb-muted', 'data-role': 'usage', text: d.steps + ' steps, ' + UI.fmt.number(u.input_tokens) + ' input and ' + UI.fmt.number(u.output_tokens) + ' output tokens, ' + UI.fmt.number(d.latency_s, 1) + ' s.' +
      (st.daily_limit !== undefined ? ' ' + st.used_today + ' of ' + st.daily_limit + ' questions used today.' : '') }));
    UI.replace.apply(null, [out].concat(parts));
  }

  window.Pages['ask-ai'] = {
    title: 'Ask AI',
    purpose: 'Ask a question in plain words; see the answer and the queries that produced it.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      el.classList.add('pb-stack');
      return ctx.Api.get('/api/status', {}, { fresh: true }).then(function (r) {
        if (!ctx.isCurrent()) return;
        ctx.setMeta(r.meta);
        var ai = (r.data && r.data.ask_ai) || {};
        if (!ai.configured) {
          headline(ctx, 'Ask AI is switched off on this portal; when it is on, ' + SCOPE + '.');
          UI.replace(el, notConfigured(UI)); return;
        }
        headline(ctx, 'Ask AI ' + SCOPE.replace(/^it /, '') + '.');
        var q = h('textarea', { id: 'ai-q', maxlength: '2000', 'aria-describedby': 'ai-help', placeholder: 'For example: What was the online share of sales in 2020-W38?' });
        var left = h('p', { class: 'pb-small', 'data-role': 'limit', role: 'status' });
        var btn = h('button', { type: 'submit', class: 'btn', text: 'Ask' });
        var err = h('p', { class: 'pb-err', role: 'alert' });
        var out = h('div', { class: 'pb-stack', 'aria-live': 'polite' });
        /* the remaining count is limit minus used, both given by the API */
        function limit(st) {
          var rest = Math.max(0, st.daily_limit - st.used_today);
          left.textContent = rest + ' of ' + st.daily_limit + ' questions left today.';
          btn.disabled = rest === 0;
        }
        limit(ai);
        var form = h('form', { class: 'chart-card ai-form', onsubmit: function (e) {
          e.preventDefault();
          var text = q.value.trim();
          if (!text) { err.textContent = 'Type a question first.'; q.focus(); return; }
          err.textContent = ''; btn.disabled = true;
          UI.replace(out, UI.skeleton(3));
          ctx.Api.post('/api/ask', { question: text }, { timeout: 120000 }).then(function (res) {
            if (!ctx.isCurrent()) return;
            btn.disabled = false; renderAnswer(ctx, out, res); if (res.data.status) limit(res.data.status);
          }, function (e2) {
            if (!ctx.isCurrent()) return;
            btn.disabled = e2.status === 429; UI.replace(out, UI.error(e2, null));
          });
        } },
          h('div', { class: 'pb-field' }, h('label', { for: 'ai-q', text: 'Your question' }), q),
          h('p', { class: 'pb-help', id: 'ai-help', text: 'Up to 2000 characters. Do not type personal data: the question is sent to an outside language-model service.' }),
          h('div', { class: 'pb-row' }, btn, left), err);
        UI.replace(el, UI.banner({ tone: 'warning', title: 'Check before you use it.', text: CAVEAT }), form, out);
      });
    }
  };
})();
