/* Global filters (period, dimension). Pages read State.get(); the shell re-calls page.load() on change.
   Option lists are placeholders until the API provides them: call State.setOptions({periods, dimensions}). */
(function () {
  'use strict';
  var values = { period: 'last_4_weeks', dimension: '' };
  var options = {
    periods: [
      { value: 'last_week', label: 'Last week' },
      { value: 'last_4_weeks', label: 'Last 4 weeks' },
      { value: 'last_13_weeks', label: 'Last 13 weeks' },
      { value: 'last_52_weeks', label: 'Last 52 weeks' }
    ],
    dimensions: [
      { value: '', label: '(All) no split' },
      { value: 'sales_channel', label: 'Channel' },
      { value: 'index_group', label: 'Index group' },
      { value: 'product_group', label: 'Product group' }
    ]
  };
  var listeners = [];
  window.State = {
    get: function () { return Object.assign({}, values); },
    set: function (patch) {
      var changed = false;
      Object.keys(patch || {}).forEach(function (k) {
        if (k in values && values[k] !== patch[k]) { values[k] = patch[k]; changed = true; }
      });
      if (changed) { var snap = window.State.get(); listeners.slice().forEach(function (fn) { fn(snap); }); }
      return changed;
    },
    subscribe: function (fn) {
      listeners.push(fn);
      return function () { listeners = listeners.filter(function (f) { return f !== fn; }); };
    },
    options: function () { return options; },
    setOptions: function (o) { options = Object.assign({}, options, o || {}); }
  };
})();
