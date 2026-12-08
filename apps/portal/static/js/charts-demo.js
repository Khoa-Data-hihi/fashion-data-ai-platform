/* Demo data for charts-demo.html. EVERY number here is fake ("demo values"); nothing comes from the warehouse. */
(function () {
  'use strict';
  var C = window.Charts;
  function host(name) { return document.querySelector('[data-demo="' + name + '"] .demo-host'); }
  var weeks = []; for (var w = 20; w <= 38; w++) weeks.push('2020-W' + w);
  function wave(base, amp, phase, drift) { return weeks.map(function (_, i) { return +(base + amp * Math.sin(i / 2.2 + phase) + drift * i).toFixed(4); }); }

  C.line(host('line'), [
    { name: 'Store', values: wave(0.052, 0.006, 0, -0.0002) },
    { name: 'Online', values: wave(0.031, 0.004, 1.5, 0.0004) },
    { name: 'Total', values: wave(0.083, 0.008, 0.6, 0.0002) }
  ], { x: weeks, format: 'index', yLabel: 'Sales (price index)', title: 'Weekly sales by channel',
    bands: [{ from: '2020-W20', to: '2020-W26', label: 'COVID-19 lockdown' }],
    markers: [{ x: '2020-W30', label: 'Summer sale starts' }, { x: '2020-W35', label: 'New collection' }] });

  C.line(host('line-cropped'), [{ name: 'Average price index', values: wave(0.0305, 0.0012, 0.3, 0.00002) }],
    { x: weeks, format: 'dec4', yLabel: 'Average price (price index)', title: 'Average price index (single series, cropped axis)', area: true });

  var many = ['Ladies', 'Men', 'Kids', 'Sport', 'Home', 'Beauty', 'Shoes'].map(function (n, i) { return { name: n, values: wave(40 + i * 12, 4, i, 0.3) }; });
  C.line(host('line-many'), many, { x: weeks, format: 'int', yLabel: 'Units (demo)', title: 'Units by index group (seven series)' });

  C.bar(host('bar-h'), [
    { label: 'Trousers', value: 18420 }, { label: 'Dress', value: 15310 }, { label: 'Sweater', value: 12980 },
    { label: 'Underwear bottom', value: 9800 }, { label: 'T-shirt', value: 9120 }, { label: 'Swimwear bottom with a long name', value: 4300 }
  ], { unit: 'units sold', format: 'int', title: 'Top product types' });

  C.bar(host('bar-v'), [
    { label: 'Ladieswear', value: 0.42 }, { label: 'Divided', value: 0.23 }, { label: 'Menswear', value: 0.14 }, { label: 'Sport', value: 0.11 }, { label: 'Baby/Children', value: 0.1 }
  ], { orientation: 'vertical', unit: 'share of sales', format: 'percent', title: 'Share of sales by index group' });

  C.stacked(host('stacked'), { categories: ['2020-W36', '2020-W37', '2020-W38'], series: [
    { name: 'Store only', values: [5200, 5400, 5100] }, { name: 'Online only', values: [2100, 2300, 2500] }, { name: 'Both channels', values: [900, 950, 1100] }
  ] }, { unit: 'customers', format: 'int', title: 'Customers by channel behaviour' });

  C.stacked(host('stacked-norm'), { categories: ['18-24', '25-34', '35-49', '50+'], series: [
    { name: 'Store', values: [60, 55, 62, 70] }, { name: 'Online', values: [30, 35, 28, 20] }, { name: 'Both', values: [10, 10, 10, 10] }
  ] }, { orientation: 'vertical', normalize: true, format: 'int', title: 'Channel mix by age band (each bar scaled to 100%)', categoryLabel: 'Age band' });

  var cohorts = ['2019-Q4', '2020-Q1', '2020-Q2', '2020-Q3'], months = ['M0', 'M1', 'M2', 'M3', 'M4', 'M5'];
  var ret = [[1, 0.42, 0.33, 0.28, 0.25, 0.22], [1, 0.4, 0.31, 0.26, 0.23, null], [1, 0.45, 0.36, 0.3, null, null], [1, 0.47, null, null, null, null]];
  C.heatmap(host('heatmap'), ret, { rows: cohorts, cols: months, format: 'percent', rowTitle: 'Cohort', colTitle: 'Months since first purchase', title: 'Cohort retention' });

  C.heatmap(host('heatmap-div'), [[0.12, -0.05, 0.02], [-0.2, 0.08, 0.15], [0.01, -0.11, 0.3]], { rows: ['Ladies', 'Men', 'Kids'], cols: ['Store', 'Online', 'Both'], format: 'percent', scale: 'diverging', rowTitle: 'Index group', colTitle: 'Channel', title: 'Change vs last year' });

  document.querySelectorAll('[data-demo="sparkline"] .demo-spark').forEach(function (e, i) {
    C.sparkline(e, wave(0.05, 0.006, i, 0.0003), { label: ['Store', 'Online'][i] + ' sales trend (demo)', format: 'index', color: C.color(i) });
  });

  C.waterfall(host('waterfall'), { start: { label: 'W37 sales', value: 0.082 }, steps: [
    { label: 'Customers', value: 0.004 }, { label: 'Visits', value: -0.006 }, { label: 'Items', value: 0.002 }, { label: 'Price', value: -0.001 }
  ], end: { label: 'W38 sales', value: 0.081 } }, { format: 'index', unit: 'sales (price index)', title: 'Why did sales change?', baseline: 'data' });

  C.contribution(host('contribution'), [
    { label: 'Online', value: 1.8 }, { label: 'Store', value: -2.6 }, { label: 'Ladieswear', value: -1.4 }, { label: 'Menswear', value: 0.7 }, { label: 'Sport', value: 0.3 }
  ], { format: 'dec1', unit: 'contribution to change (percentage points)', title: 'Contribution to the change in sales' });

  var pts = []; for (var i = 0; i < 24; i++) pts.push({ x: 18 + i * 2.2, y: +(0.02 + 0.0007 * i + 0.004 * Math.sin(i * 1.7)).toFixed(4), label: 'Segment ' + (i + 1), group: i % 2 ? 'Online' : 'Store' });
  C.scatter(host('scatter'), pts, { xLabel: 'Age', yLabel: 'Spend (price index)', xFormat: 'int', yFormat: 'index', title: 'Spend against age', groups: ['Store', 'Online'] });
  document.documentElement.setAttribute('data-ready', '1');
})();
