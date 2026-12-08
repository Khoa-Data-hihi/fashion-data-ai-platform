/* App shell: hash router, grouped sidebar navigation (a select under 640 px), global filter bar, data notes, page lifecycle.
   Pages register in window.Pages[slug] (see js/pages/*.js and docs/design/ui-guidelines.md sections 9 and 12). */
(function () {
  'use strict';
  var UI = window.UI, Api = window.Api, State = window.State, h = UI.h;
  var BRAND = 'Fashion Data Platform';
  /* Three fixed groups (docs/design.md section 12). Routes stay '#/<slug>'. */
  var GROUPS = [
    { id: 'dashboard', label: 'Dashboard', tabs: [
      { slug: 'overview', label: 'Overview' }, { slug: 'trends', label: 'Trends' },
      { slug: 'customers', label: 'Customers' }, { slug: 'products', label: 'Products' }] },
    { id: 'ask-actions', label: 'Ask & actions', tabs: [
      { slug: 'recommendations', label: 'Recommendations' }, { slug: 'question-board', label: 'Question board' },
      { slug: 'review-desk', label: 'Review desk' }, { slug: 'alerts', label: 'Alerts' },
      { slug: 'ask-ai', label: 'Ask AI', optional: 'ask_ai' }] },
    { id: 'data-architecture', label: 'Data architecture', tabs: [
      { slug: 'semantic-catalog', label: 'Semantic catalog' }, { slug: 'platform', label: 'Platform' }] }
  ];
  var TABS = [];
  GROUPS.forEach(function (g) { g.tabs.forEach(function (t) { t.group = g.id; TABS.push(t); }); });
  var els = {}, status = { askAi: false, meta: {}, error: null }, token = 0, route = { slug: 'overview', params: {} }, pageMeta = null;
  var NARROW = window.matchMedia ? window.matchMedia('(max-width: 1023px)') : { matches: false };

  function parseHash() {
    var raw = (window.location.hash || '').replace(/^#\/?/, ''), parts = raw.split('?');
    var slug = parts[0] || 'overview', params = {};
    new URLSearchParams(parts[1] || '').forEach(function (v, k) { params[k] = v; });
    return { slug: slug, params: params };
  }
  function shown(t) { return !t.optional || status.askAi; }
  function tabHref(slug) { return '#/' + slug; }

  /* ---------- navigation: sidebar groups + the small-screen select ---------- */
  function buildNav() {
    UI.replace(els.nav, GROUPS.map(function (g) {
      var titleId = 'nav-group-' + g.id;
      return h('div', { class: 'nav-group', 'data-group': g.id },
        h('p', { class: 'nav-group__title', id: titleId, text: g.label }),
        h('ul', { class: 'nav-list', 'aria-labelledby': titleId }, g.tabs.filter(shown).map(function (t) {
          return h('li', null, h('a', { class: 'nav-link', href: tabHref(t.slug), 'data-tab': t.slug }, t.label));
        })));
    }));
    UI.replace(els.pick, GROUPS.map(function (g) {
      return h('optgroup', { label: g.label }, g.tabs.filter(shown).map(function (t) { return h('option', { value: t.slug }, t.label); }));
    }));
    markCurrent();
  }
  function markCurrent() {
    Array.prototype.forEach.call(els.nav.querySelectorAll('a'), function (a) {
      if (a.getAttribute('data-tab') === route.slug) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    if (els.pick.value !== route.slug) els.pick.value = route.slug;
  }
  /* up/down arrows, Home and End move between the sidebar links (Tab still works as usual) */
  function navKeys(e) {
    var links = Array.prototype.slice.call(els.nav.querySelectorAll('a.nav-link'));
    var i = links.indexOf(document.activeElement), j = null;
    if (i < 0) return;
    if (e.key === 'ArrowDown') j = Math.min(i + 1, links.length - 1); else if (e.key === 'ArrowUp') j = Math.max(i - 1, 0);
    else if (e.key === 'Home') j = 0; else if (e.key === 'End') j = links.length - 1;
    if (j !== null) { e.preventDefault(); links[j].focus(); }
  }
  function setDrawer(open) {
    els.shell.classList.toggle('shell--nav-open', open);
    els.toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    els.scrim.hidden = !open;
    if (open) { var cur = els.nav.querySelector('a[aria-current]') || els.nav.querySelector('a'); if (cur) cur.focus(); }
  }

  /* ---------- page chrome ---------- */
  function mergedMeta(extra) { return Object.assign({}, status.meta, extra || {}); }
  function renderBanner(meta) {
    UI.replace(els.banner, UI.dataBanner(meta));
    if (status.error) els.banner.appendChild(UI.banner({ tone: 'warning', title: 'The portal API is not reachable.', text: status.error.message + ' ' + (status.error.hint || '') }));
  }
  function renderStatus(meta) {
    var s = els.header.querySelector('.asof');
    if (s) UI.replace(s, UI.asofContent(meta));
  }

  function pageCtx(page, mine) {
    return {
      Api: Api, State: State, UI: UI, Charts: window.Charts,
      filters: State.get(), params: route.params, route: route,
      isCurrent: function () { return mine === token; },
      setMeta: function (meta) {
        if (mine !== token) return;
        pageMeta = meta || null; renderBanner(mergedMeta(meta)); renderStatus(mergedMeta(meta));
      },
      /* the page's headline sentence (built from API values) goes under the title */
      setHeadline: function (text) {
        if (mine !== token) return;
        var slot = els.header.querySelector('.page-headline');
        if (slot) { slot.textContent = text || ''; slot.hidden = !text; }
      }
    };
  }

  function loadBody(page, mine) {
    var ctx = pageCtx(page, mine);
    UI.replace(els.body, UI.skeleton(3));
    var done = function (err) {
      if (mine !== token) return;
      if (err) UI.replace(els.body, UI.error(err.name === 'ApiError' ? err : { message: 'This page failed to render.', hint: String(err && err.message || err) }, function () { loadBody(page, ++token); }));
    };
    var holder = h('div', { class: 'page-body__content' });
    try {
      var res = page.load(ctx, holder);
      Promise.resolve(res).then(function () { if (mine === token) UI.replace(els.body, holder); }, done);
    } catch (e) { done(e); }
  }

  function renderRoute(focusTitle) {
    route = parseHash();
    /* all tabs are routable: an unconfigured optional page explains itself, only its nav item is hidden */
    var tab = TABS.filter(function (t) { return t.slug === route.slug; })[0];
    if (!tab || !(window.Pages || {})[route.slug]) { window.location.replace(tabHref('overview')); return; }
    var page = window.Pages[route.slug], mine = ++token;
    Object.keys(route.params).forEach(function (k) { if (k === 'period' || k === 'dimension') { var patch = {}; patch[k] = route.params[k]; State.set(patch); } });
    markCurrent(); pageMeta = null; renderBanner(mergedMeta());
    document.title = (page.title || tab.label) + ' – ' + BRAND;
    UI.replace(els.header, UI.pageHeader({ title: page.title || tab.label, purpose: page.purpose, meta: status.meta }));
    renderFilters(page, mine);
    loadBody(page, mine);
    if (NARROW.matches) setDrawer(false);
    if (focusTitle) { var t = document.getElementById('page-title'); if (t) t.focus({ preventScroll: true }); window.scrollTo(0, 0); }
  }

  function renderFilters(page, mine) {
    var f = page.filters;
    if (f === undefined) f = ['period', 'dimension'];
    if (!f || !f.length) { UI.replace(els.filters); return; }
    var opts = State.options(), map = { period: { name: 'period', label: 'Period', options: opts.periods }, dimension: { name: 'dimension', label: 'Split by', options: opts.dimensions } };
    UI.replace(els.filters, UI.filterBar({
      fields: f.map(function (k) { return map[k]; }).filter(Boolean), values: State.get(),
      onChange: function (name, value) {
        var patch = {}; patch[name] = value; State.set(patch);
        var q = new URLSearchParams(); var s = State.get(); Object.keys(s).forEach(function (k) { if (s[k]) q.set(k, s[k]); });
        history.replaceState(null, '', '#/' + route.slug + (q.toString() ? '?' + q.toString() : ''));
        route.params = Object.fromEntries(q.entries());
        loadBody(page, ++token);
      }
    }));
  }

  function init() {
    els = { shell: document.querySelector('.shell'), nav: document.getElementById('tab-nav'), pick: document.getElementById('page-pick'),
      toggle: document.getElementById('nav-toggle'), scrim: document.getElementById('nav-scrim'),
      banner: document.getElementById('data-banner'), header: document.getElementById('page-header'),
      filters: document.getElementById('filters'), body: document.getElementById('page-body') };
    /* the skip link must not change the hash: the router would treat #main as a page */
    document.querySelector('.skip-link').addEventListener('click', function (e) { e.preventDefault(); document.getElementById('main').focus(); });
    els.nav.addEventListener('keydown', navKeys);
    els.pick.addEventListener('change', function () { if (els.pick.value && els.pick.value !== route.slug) window.location.hash = tabHref(els.pick.value); });
    els.toggle.addEventListener('click', function () { setDrawer(els.toggle.getAttribute('aria-expanded') !== 'true'); });
    els.scrim.addEventListener('click', function () { setDrawer(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && els.shell.classList.contains('shell--nav-open')) { setDrawer(false); els.toggle.focus(); }
    });
    route = parseHash(); buildNav(); renderBanner(mergedMeta());
    UI.replace(els.body, UI.skeleton(3));
    Api.get('/api/status').then(function (r) {
      var d = r.data || {};
      status.askAi = !!((d.ask_ai && d.ask_ai.configured) || d.ask_ai_configured);
      status.meta = r.meta || {};
    }, function (err) { status.error = err; }).then(function () {
      buildNav(); renderRoute(false);
      window.addEventListener('hashchange', function () { buildNav(); renderRoute(true); });
      document.documentElement.setAttribute('data-ready', '1');
    });
  }
  window.App = { tabs: TABS, groups: GROUPS, status: status, reload: function () { renderRoute(false); } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
