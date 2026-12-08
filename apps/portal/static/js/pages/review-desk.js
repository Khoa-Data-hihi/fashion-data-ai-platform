/* Page module: Review desk (v0.2 layout). Reports produced by the analysis workflows (docs/reports/*.md), their evidence and
   evidence check, and the human review control.
   Data: GET /api/reports, GET /api/reports/{name}, POST /api/reports/{name}/review, GET /api/status.
   The Markdown renderer below is deliberately tiny and SAFE: every piece of text goes through textContent (UI.h), never innerHTML. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};

  /* ---------- safe minimal Markdown ---------- */
  function safeHref(u) {
    u = String(u || '').trim();
    if (/^https?:\/\//i.test(u)) return { href: u, external: true };
    if (/^[a-z][a-z0-9+.\-]*:/i.test(u) || u.indexOf('//') === 0) return null;      /* javascript:, data:, mailto:, //host ... */
    return { href: u, external: false };
  }
  var INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[E\d+\])|(\[[^\]\n]+\]\([^)\s]+\))/g;

  function inline(UI, text, opts) {
    var out = [], last = 0, m, h = UI.h;
    INLINE.lastIndex = 0;
    while ((m = INLINE.exec(text)) !== null) {
      if (m.index > last) out.push(document.createTextNode(text.slice(last, m.index)));
      var tok = m[0];
      if (m[1]) out.push(h('code', { text: tok.slice(1, -1) }));
      else if (m[2]) out.push(h('strong', null, inline(UI, tok.slice(2, -2), opts)));
      else if (m[3]) out.push(h('em', null, inline(UI, tok.slice(1, -1), opts)));
      else if (m[4]) {
        var id = tok.slice(1, -1);
        if (opts.evidence && opts.evidence[id]) out.push(opts.ref(id));
        else out.push(document.createTextNode(tok));
      } else if (m[5]) {
        var lm = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(tok), link = lm && safeHref(lm[2]);
        if (link) out.push(h('a', { href: link.href, rel: 'noopener noreferrer', target: link.external ? '_blank' : null }, lm[1]));
        else out.push(document.createTextNode(lm ? lm[1] + ' (' + lm[2] + ')' : tok));
      }
      last = m.index + tok.length;
      INLINE.lastIndex = last;                                                  /* nested inline() calls share the regex */
    }
    if (last < text.length) out.push(document.createTextNode(text.slice(last)));
    return out;
  }

  function splitRow(line) { return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(function (c) { return c.trim(); }); }

  function renderMarkdown(UI, md, opts) {
    var h = UI.h, root = h('div', { class: 'rd-body' }), lines = String(md || '').replace(/\r/g, '').split('\n'), i = 0;
    opts = opts || {};
    function para(buf) { if (buf.length) root.appendChild(h('p', null, inline(UI, buf.join(' '), opts))); }
    var buf = [];
    while (i < lines.length) {
      var ln = lines[i], t = ln.trim(), m;
      if (/^```/.test(t)) {                                                    /* fenced code */
        para(buf); buf = []; var code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i].trim())) { code.push(lines[i]); i++; }
        i++; root.appendChild(h('pre', null, h('code', { text: code.join('\n') }))); continue;
      }
      if (/^<!--/.test(t)) { while (i < lines.length && lines[i].indexOf('-->') < 0) i++; i++; continue; }   /* html comment: dropped, never rendered */
      if (!t) { para(buf); buf = []; i++; continue; }
      if ((m = /^(#{1,4})\s+(.*)$/.exec(t))) { para(buf); buf = []; root.appendChild(h('h' + Math.min(m[1].length + 1, 5), null, inline(UI, m[2], opts))); i++; continue; }
      if (/^\|.*\|$/.test(t) && i + 1 < lines.length && /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$/.test(lines[i + 1].trim())) {   /* table */
        para(buf); buf = [];
        var head = splitRow(t), rows = []; i += 2;
        while (i < lines.length && /^\|.*\|$/.test(lines[i].trim())) { rows.push(splitRow(lines[i])); i++; }
        root.appendChild(h('div', { class: 'table-wrap' }, h('table', { class: 'data-table' },
          h('thead', null, h('tr', null, head.map(function (c) { return h('th', { scope: 'col' }, inline(UI, c, opts)); }))),
          h('tbody', null, rows.map(function (r) { return h('tr', null, r.map(function (c) { return h('td', null, inline(UI, c, opts)); })); })))));
        continue;
      }
      if (/^(\s*)([-*]|\d+[.)])\s+/.test(ln)) {                                /* list (one level; nested items are flattened) */
        para(buf); buf = [];
        var ordered = /^\s*\d/.test(ln), items = [];
        while (i < lines.length && /^(\s*)([-*]|\d+[.)])\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*([-*]|\d+[.)])\s+/, '')); i++; }
        root.appendChild(h(ordered ? 'ol' : 'ul', null, items.map(function (x) { return h('li', null, inline(UI, x, opts)); })));
        continue;
      }
      if (/^>/.test(t)) { para(buf); buf = []; var q = []; while (i < lines.length && /^>/.test(lines[i].trim())) { q.push(lines[i].trim().replace(/^>\s?/, '')); i++; } root.appendChild(h('blockquote', null, inline(UI, q.join(' '), opts))); continue; }
      buf.push(t); i++;
    }
    para(buf);
    return root;
  }

  /* ---------- views ---------- */
  function statusTag(UI, st) { return UI.badge(st === 'published' ? 'Published' : st === 'reviewed' ? 'Reviewed' : 'Draft', st === 'published' ? 'published' : st === 'reviewed' ? 'reviewed' : 'draft'); }
  function tagFor(UI, ok, okText, badText) {
    return UI.h('span', { class: 'pb-tag ' + (ok ? 'pb-tag--good' : 'pb-tag--bad') }, (ok ? '✔ ' : '✖ ') + (ok ? okText : badText));
  }
  /* "analysis-assortment-review" -> "Assortment review" (the workflow name, in words) */
  function workflow(skill) {
    var s = String(skill || '').replace(/^analysis-/, '').replace(/[-_]+/g, ' ');
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : 'Analysis workflow';
  }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }

  function listView(ctx, el) {
    var UI = ctx.UI, h = UI.h;
    return ctx.Api.get('/api/reports').then(function (r) {
      if (!ctx.isCurrent()) return;
      var meta = r.meta || {};
      ctx.setMeta(meta);
      var reports = r.data.reports || [];
      var by = { draft: 0, reviewed: 0, published: 0 }, passing = 0;
      reports.forEach(function (x) { by[x.status] = (by[x.status] || 0) + 1; if (x.precheck && x.precheck.ok) passing += 1; });
      ctx.setHeadline(!reports.length ? 'There are no reports to review yet.'
        : plural(reports.length, 'report', 'reports') + ' on the desk: ' + by.draft + ' ' + (by.draft === 1 ? 'is a draft' : 'are drafts') + ' waiting for a person to review, and ' +
          (passing === reports.length ? 'all ' + passing : passing + ' of ' + reports.length) + ' pass the evidence check.');
      var parts = [
        h('div', { class: 'kpi-row' },
          UI.kpiTile({ label: 'Drafts', value: UI.fmt.number(by.draft), period: 'Waiting for review' }),
          UI.kpiTile({ label: 'Reviewed', value: UI.fmt.number(by.reviewed), period: 'Read and checked by a person' }),
          UI.kpiTile({ label: 'Published', value: UI.fmt.number(by.published), period: 'Shared after a fresh check' }),
          UI.kpiTile({ label: 'Evidence check passes', value: passing + ' of ' + reports.length, delta: { text: passing === reports.length ? '✔ no failures' : '✖ ' + (reports.length - passing) + ' failing', tone: passing === reports.length ? 'good' : 'bad' }, period: 'Static check of each file' })),
        h('p', { class: 'pb-small pb-muted rd-intro', text: 'Reports produced by the analysis workflows start as drafts. A person reads each report, checks where every number comes from and then marks it reviewed. The check on this list only reads the files; open a report to re-run its evidence.' })
      ];
      if (!reports.length) parts.push(UI.empty('No reports yet', 'Reports appear here when an analysis workflow writes one.'));
      else {
        parts.push(h('div', { class: 'rd-list', role: 'list', 'aria-label': 'Reports' }, reports.map(function (x) {
          var pc = x.precheck || {}, href = '#/review-desk?report=' + encodeURIComponent(x.file);
          return h('article', { class: 'report-card', role: 'listitem' },
            h('h2', { class: 'report-card__title' }, h('a', { href: href, text: x.title })),
            h('div', { class: 'report-card__meta pb-row' }, statusTag(UI, x.status), h('span', { text: workflow(x.skill) }), h('span', { text: 'Created ' + x.created })),
            h('div', { class: 'pb-row pb-small' }, tagFor(UI, pc.ok, 'Evidence check passes', 'Evidence check fails'),
              h('span', { class: 'pb-muted', text: plural(pc.errors || 0, 'error', 'errors') + ', ' + plural(pc.warnings || 0, 'warning', 'warnings') })),
            h('div', { class: 'report-card__actions' }, UI.action({ href: href, text: x.status === 'draft' ? 'Review this report' : 'Open report' })));
        })));
      }
      parts.push(UI.footnote({ dataThrough: meta.data_through, text: 'Reports hold aggregates only. Report statuses: draft, reviewed, published.' }));
      UI.replace.apply(null, [el].concat(parts));
    });
  }

  function guaranteeBox(UI) {
    var h = UI.h;
    return h('div', { class: 'rd-guarantee' },
      h('p', { class: 'pb-h3', text: 'What the review control guarantees, and what it does not' }),
      h('ul', { class: 'pb-small' },
        h('li', null, h('strong', { text: 'Guarantees: ' }), 'the analysis workflows cannot change a status on their own; any edit of the text or evidence after a review is detected by the evidence check; publishing needs a fresh passing re-run.'),
        h('li', null, h('strong', { text: 'Does not guarantee: ' }), 'it does not check who you are. Anyone with file access can edit the report or type a name. It is a tripwire against accidental self-review, not a security boundary. The real control is that a person reads the report and version control records who committed the change.')));
  }

  function precheckBox(UI, pc) {
    var h = UI.h, items = [];
    function lineOf(s) { var m = /\bline\s+(\d+)/i.exec(s); return m ? m[1] : null; }
    function item(kind, s) {
      var ln = lineOf(s);
      return h('li', null, h('span', { class: 'pb-tag ' + (kind === 'error' ? 'pb-tag--bad' : 'pb-tag--warn'), text: (kind === 'error' ? '✖ Error' : '⚠ Warning') }), ' ',
        ln ? h('span', { class: 'rd-line', text: 'line ' + ln + ': ' }) : null, s);
    }
    (pc.errors || []).forEach(function (s) { items.push(item('error', s)); });
    (pc.warnings || []).forEach(function (s) { items.push(item('warning', s)); });
    return h('section', { class: 'chart-card', 'aria-labelledby': 'rd-pc' },
      h('h2', { class: 'chart-card__title', id: 'rd-pc', text: 'Evidence check' }),
      h('p', { class: 'chart-card__takeaway' }, tagFor(UI, pc.ok, 'Passes', 'Fails'), ' ',
        pc.reran ? plural(pc.evidence_checked || 0, 'number was', 'numbers were') + ' re-checked against the data just now.' : 'Static check only: the evidence was not re-run.'),
      items.length ? h('ul', { class: 'rd-check' }, items) : h('p', { class: 'pb-small', text: 'No errors or warnings.' }));
  }

  function reviewBox(ctx, d, status) {
    var UI = ctx.UI, h = UI.h, cur = d.front_matter.status;
    var enabled = !!(status && status.review_actions_enabled) && !!d.review_enabled;
    var next = cur === 'draft' ? 'reviewed' : cur === 'reviewed' ? 'published' : null;
    var label = next === 'published' ? 'Publish' : 'Mark reviewed';
    var box = h('section', { class: 'chart-card', 'aria-labelledby': 'rd-rv' }, h('h2', { class: 'chart-card__title', id: 'rd-rv', text: 'Review' }));
    var result = h('div', { 'aria-live': 'polite' });
    if (!next) {
      box.appendChild(h('p', { text: 'This report is already published. There is no further step.' }));
    } else if (!enabled) {
      box.appendChild(h('button', { type: 'button', class: 'btn', disabled: true, 'aria-describedby': 'rd-why' }, label));
      box.appendChild(h('p', { id: 'rd-why', class: 'pb-small' }, h('strong', { text: 'Disabled: ' }), 'review actions are switched off on this portal. Review the report from the command line instead, or ask an administrator to switch them on.'));
      box.appendChild(UI.details({ summary: 'How to review without the button' },
        h('p', { class: 'pb-small' }, 'Command line: ', h('code', { class: 'pb-mono', text: 'uv run python -m fdp_mcp.reports review docs/reports/<file>.md --reviewer "Your Name"' })),
        h('p', { class: 'pb-small' }, 'An administrator can switch the button on by setting ', h('code', { class: 'pb-mono', text: 'FDP_PORTAL_ALLOW_REVIEW=1' }), ' and restarting the portal.')));
    } else {
      var name = h('input', { id: 'rd-name', type: 'text', maxlength: '80', autocomplete: 'name', required: true });
      var btn2 = h('button', { type: 'button', class: 'btn', text: label });
      var err = h('p', { class: 'pb-err', role: 'alert' });
      btn2.addEventListener('click', function () {
        var who = name.value.trim();
        if (!who) { err.textContent = 'Enter your name first: the reviewer is recorded in the report.'; name.focus(); return; }
        err.textContent = ''; btn2.disabled = true;
        ctx.Api.post('/api/reports/' + encodeURIComponent(d.file) + '/review', { reviewer: who }).then(function (r) {
          var x = r.data;
          UI.replace(result, UI.banner({ tone: 'info', title: 'Done.', text: 'Status moved from ' + x.previous_status + ' to ' + x.status + ', reviewer ' + x.reviewer + '. Evidence check: ' + ((x.precheck && x.precheck.summary) || '') }));
          btn2.hidden = true;
        }, function (e) {
          btn2.disabled = false;
          UI.replace(result, UI.error(e, null));
        });
      });
      box.appendChild(h('div', { class: 'pb-form' }, h('div', { class: 'pb-field' }, h('label', { for: 'rd-name', text: 'Your name (the reviewer)' }), name), btn2));
      box.appendChild(h('p', { class: 'pb-help', text: 'Moves the report from ' + cur + ' to ' + next + '. Names of automated workflows are refused.' }));
      box.appendChild(err);
    }
    box.appendChild(result);
    box.appendChild(guaranteeBox(UI));
    return box;
  }

  function detailView(ctx, el, file) {
    var UI = ctx.UI, h = UI.h;
    return Promise.all([ctx.Api.get('/api/reports/' + encodeURIComponent(file)), ctx.Api.get('/api/status').then(function (s) { return s.data; }, function () { return null; })]).then(function (res) {
      if (!ctx.isCurrent()) return;
      var r = res[0], d = r.data, fm = d.front_matter || {}, ev = d.evidence || [], pc = d.precheck || {}, meta = r.meta || {};
      ctx.setMeta(meta);
      var st = fm.status === 'published' ? 'published' : fm.status === 'reviewed' ? 'reviewed' : 'a draft';
      ctx.setHeadline('This report is ' + st + (fm.reviewer ? ', reviewed by ' + fm.reviewer : ' and nobody has reviewed it yet') + '; ' +
        (pc.ok ? 'its evidence check passes' : 'its evidence check fails') + (pc.reran ? ' with ' + plural(pc.evidence_checked || 0, 'number', 'numbers') + ' re-checked.' : ' (static check only).'));
      var evById = {};
      ev.forEach(function (e) { evById[e.id] = e; });
      var evCard = UI.chartCard({ title: 'Evidence: where each number comes from', takeaway: 'Each [E#] in the text points to a row here; the number is checked against a fresh query result.', sub: plural(ev.length, 'evidence entry', 'evidence entries') + '.' });
      evCard.card.id = 'rd-evidence';
      function jump(id) {
        var row = document.getElementById('ev-' + id);
        if (!row) return;
        Array.prototype.forEach.call(document.querySelectorAll('tr.rd-hit'), function (x) { x.classList.remove('rd-hit'); });
        row.classList.add('rd-hit'); row.setAttribute('tabindex', '-1'); row.scrollIntoView({ block: 'center' }); row.focus();
      }
      function ref(id) {
        return h('button', { type: 'button', class: 'rd-ref', 'aria-label': 'Evidence ' + id + ': jump to its row', onclick: function () { jump(id); } }, id);
      }
      var failIds = {};
      (pc.errors || []).forEach(function (s) { var m = /evidence (E\d+)\b/.exec(s); if (m) failIds[m[1]] = true; });
      var evTable = h('div', { class: 'table-wrap' }, h('table', { class: 'data-table' },
        h('caption', { class: 'sr-only', text: ev.length + ' evidence entries' }),
        h('thead', null, h('tr', null, ['Id', 'Value', 'Re-run', 'Query', 'Arguments', 'Path'].map(function (c, i) { return h('th', { scope: 'col', class: i === 1 ? 'num' : null }, c); }))),
        h('tbody', null, ev.map(function (e) {
          var res2 = !pc.reran ? h('span', { class: 'pb-tag', text: 'Not re-run' }) : failIds[e.id] ? h('span', { class: 'pb-tag pb-tag--bad', text: '✖ FAIL' }) : h('span', { class: 'pb-tag pb-tag--good', text: '✔ PASS' });
          return h('tr', { id: 'ev-' + e.id }, h('th', { scope: 'row', text: e.id }),
            h('td', { class: 'num', text: e.display !== undefined && e.display !== null ? String(e.display) : String(e.value) }), h('td', null, res2),
            h('td', { text: e.tool }), h('td', null, h('code', { class: 'pb-mono', text: JSON.stringify(e.args) })), h('td', null, h('code', { class: 'pb-mono', text: e.path })));
        }))));
      if (!ev.length) evCard.body.appendChild(UI.empty('No evidence entries', 'This report cites no numbers, so there is nothing to re-run.'));
      else evCard.body.appendChild(evTable);

      var body = renderMarkdown(UI, d.body, { evidence: evById, ref: ref });
      UI.replace(el,
        h('p', null, h('a', { href: '#/review-desk', text: '← All reports' })),
        h('div', { class: 'kpi-row' },
          UI.kpiTile({ label: 'Status', value: fm.status === 'published' ? 'Published' : fm.status === 'reviewed' ? 'Reviewed' : 'Draft', period: 'Reviewer: ' + (fm.reviewer || 'none yet') }),
          UI.kpiTile({ label: 'Evidence check', value: pc.ok ? 'Passes' : 'Fails', delta: { text: (pc.ok ? '✔ ' : '✖ ') + plural((pc.errors || []).length, 'error', 'errors') + ', ' + plural((pc.warnings || []).length, 'warning', 'warnings'), tone: pc.ok ? 'good' : 'bad' }, period: pc.reran ? 'Re-run just now' : 'Static check' }),
          UI.kpiTile({ label: 'Numbers cited', value: UI.fmt.number(ev.length), period: 'Each one linked to its query' }),
          UI.kpiTile({ label: 'Created', value: fm.created || UI.fmt.nil, period: 'Data through ' + (fm.data_through || meta.data_through || '') })),
        h('div', { class: 'grid-main' },
          h('section', { class: 'chart-card rd-report', 'aria-label': 'Report text' },
            h('p', { class: 'pb-row pb-small pb-muted' }, statusTag(UI, fm.status), h('span', { text: 'Produced by the analysis workflow: ' + workflow(fm.skill) })),
            fm.question ? h('p', { class: 'rd-question' }, h('strong', { text: 'Question: ' }), fm.question) : null,
            body),
          h('div', { class: 'side-stack' }, precheckBox(UI, pc), reviewBox(ctx, d, res[1]))),
        evCard.card,
        UI.footnote({ dataThrough: meta.data_through, text: 'The report text is shown as plain formatted text; no HTML from the file is ever executed.' }));
    });
  }

  window.Pages['review-desk'] = {
    title: 'Review desk',
    purpose: 'Read the reports produced by the analysis workflows, check where every number comes from, then mark them reviewed.',
    filters: [],
    renderMarkdown: renderMarkdown,
    load: function (ctx, el) {
      el.classList.add('pb-stack');
      var file = ctx.params && ctx.params.report;
      return file ? detailView(ctx, el, file) : listView(ctx, el);
    }
  };
})();
