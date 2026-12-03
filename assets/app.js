/* 深圳 ⇄ 大湾区·澳门 直通巴士时刻表
   Static search client: loads the pre-built dataset and filters it in-browser. */
(function () {
  'use strict';

  var DATA = window.__BUS_DATA__;
  if (!DATA) {
    document.getElementById('resultCount').textContent = '数据加载失败';
    return;
  }

  var ROUTES = DATA.routes;
  var PLACES = DATA.places;
  var META = DATA.meta;

  // ------------------------------------------------------------------ helpers
  var $ = function (id) { return document.getElementById(id); };

  function ymd(d) {
    return d.getFullYear() + '-' +
      String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  }
  function parseYmd(s) {
    var p = (s || '').split('-');
    return new Date(+p[0], +p[1] - 1, +p[2]);
  }
  var DOW_CN = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
  var DOW_SHORT = ['日', '一', '二', '三', '四', '五', '六'];

  // ---- Hong Kong public holidays ------------------------------------------
  var HOLIDAYS = {};
  Object.keys(META.holidays || {}).forEach(function (y) {
    META.holidays[y].forEach(function (h) { HOLIDAYS[h.date] = h.name; });
  });
  function holidayOf(dateStr) { return HOLIDAYS[dateStr] || null; }

  // ---- currency ------------------------------------------------------------
  var CUR_SYM = { CNY: '¥', HKD: 'HK$', MOP: 'MOP$', MOP_: 'MOP$' };
  function fmtFare(r) {
    var out = { main: '', alt: '', num: null, cur: r.currency };
    if (r.fareAlts && r.fareAlts.length) {
      // dual currency, e.g. HK$100 / ¥80
      out.num = r.fare;
      out.main = (r.currency === 'HKD' ? 'HK$' : '¥') + r.fare;
      out.alt = r.fareAlts.map(function (a) {
        return (a.currency === 'HKD' ? 'HK$' : '¥') + a.amount;
      }).join(' / ');
      if (r.fareAlts[0].currency === 'CNY') {
        out.main = 'HK$' + r.fare;
        out.alt = '¥' + r.fareAlts[0].amount;
      }
      return out;
    }
    if (r.fare !== null && r.fare !== undefined) {
      out.num = r.fare;
      if (r.currency === 'HKD') out.main = 'HK$' + r.fare;
      else if (r.currency === 'MOP') out.main = 'MOP$' + r.fare;
      else out.main = '¥' + r.fare;
      return out;
    }
    out.main = r.fareRaw && r.fareRaw !== '/' ? r.fareRaw : '—';
    return out;
  }

  // ---- departure expansion -------------------------------------------------
  function toMin(hhmm) {
    var p = hhmm.split(':');
    return (+p[0]) * 60 + (+p[1]);
  }
  function fmtMin(m) {
    m = ((m % 1440) + 1440) % 1440;
    return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
  }

  // Does a segment's day rule apply on the selected date?
  function dayApplies(seg, dow, isHoliday) {
    switch (seg.days) {
      case 'all': return true;
      case 'weekday': case 'mon-fri': return dow >= 1 && dow <= 5;
      case 'weekend': return dow === 0 || dow === 6;
      case 'holiday': return !!isHoliday;
      default: return true;
    }
  }

  // Departures and the service window for a route on the selected date.
  function serviceFor(route, date) {
    var dow = date.getDay();
    var hol = holidayOf(ymd(date));
    var deps = [];
    var win = null;
    (route.segments || []).forEach(function (seg) {
      if (!dayApplies(seg, dow, hol)) return;
      if (seg.explicit && seg.explicit.length) {
        seg.explicit.forEach(function (t) { deps.push(toMin(t)); });
        return;
      }
      if (!seg.from || !seg.to) return;
      var start = toMin(seg.from), end = toMin(seg.to);
      var hs = (seg.headways && seg.headways.length) ? seg.headways
             : (seg.headway ? [seg.headway] : []);
      if (!hs.length) {
        // a published window without a headway: first and last bus only
        var w = { from: start, to: end };
        if (!win || w.from < win.from) win = { from: w.from, to: w.to };
        return;
      }
      if (end < start) end += 1440;            // service runs past midnight
      var t = start, i = 0, guard = 0;
      while (t <= end && guard++ < 500) {
        deps.push(t % 1440);
        t += hs[i % hs.length];
        i++;
      }
    });
    var uniq = Array.from(new Set(deps)).sort(function (a, b) { return a - b; });
    return { deps: uniq, window: win };
  }

  // ---- pinyin / initial matching ------------------------------------------
  // A query matches a place when it is a prefix of the pinyin or of the
  // initials, or a substring of the Chinese name.
  var SCRIPT_MAP = META.scriptMap || {};

  // Fold Traditional Chinese input down to the Simplified form used in the
  // data, so 澳門 finds 澳门 and 廣州 finds 广州.
  function foldScript(s) {
    if (!s) return s;
    return s.replace(/[㐀-鿿]/g, function (ch) {
      return SCRIPT_MAP[ch] || ch;
    });
  }

  function norm(s) { return foldScript((s || '').trim().toLowerCase()).replace(/\s+/g, ''); }

  function matchScore(place, q) {
    if (!q) return 0;
    var name = place.name.toLowerCase();
    var alt = (place.alt || '').toLowerCase();
    if (name === q || alt === q) return 100;
    if (name.indexOf(q) === 0 || alt.indexOf(q) === 0) return 90;
    if (place.py.indexOf(q) === 0) return 80;
    if (place.init.indexOf(q) === 0) return 70;
    if (name.indexOf(q) >= 0 || alt.indexOf(q) >= 0) return 60;
    if (place.py.indexOf(q) >= 0) return 50;
    if (place.init.indexOf(q) >= 0) return 40;
    return -1;
  }

  // City names are also searchable (e.g. "fs" -> 佛山)
  var CITY_INDEX = {};
  var CITY_BY_KEY = {};
  META.gbaCities.forEach(function (c) {
    var p = PLACES[c] || { name: c, py: '', init: '', alt: '', region: '', city: c };
    CITY_INDEX[c] = p;
    CITY_BY_KEY[norm(c)] = c;
  });

  // canonical (Simplified) GBA city for a free-text value, or '' if it is not one
  function canonicalCity(s) {
    return CITY_BY_KEY[norm(s)] || '';
  }

  function searchPlaces(q, limit) {
    var query = norm(q);
    if (!query) return [];
    var hits = [];
    Object.keys(PLACES).forEach(function (name) {
      var pl = PLACES[name];
      var sc = matchScore(pl, query);
      if (sc > 0) hits.push({ place: pl, score: sc, isCity: false });
    });
    META.gbaCities.forEach(function (c) {
      var pl = CITY_INDEX[c];
      var sc = matchScore(pl, query);
      if (sc > 0) hits.push({ place: pl, score: sc + 5, isCity: true });
    });
    hits.sort(function (a, b) { return b.score - a.score || a.place.name.length - b.place.name.length; });
    // drop duplicate names (a city may also be a place)
    var seen = {}, out = [];
    hits.forEach(function (h) {
      if (seen[h.place.name]) return;
      seen[h.place.name] = 1;
      out.push(h);
    });
    return out.slice(0, limit || 12);
  }

  // A filter string resolves to a set of place names.
  function resolveFilter(q) {
    var query = norm(q);
    if (!query) return null;
    var names = {};
    var isCityHit = false;
    META.gbaCities.forEach(function (c) {
      var pl = CITY_INDEX[c];
      if (matchScore(pl, query) > 0) { isCityHit = true; names[c] = 1; }
    });
    if (isCityHit) {
      // a city query also pulls in every place belonging to that city
      Object.keys(PLACES).forEach(function (name) {
        if (PLACES[name].city && META.gbaCities.indexOf(PLACES[name].city) >= 0 &&
            matchScore(CITY_INDEX[PLACES[name].city], query) > 0) {
          names[name] = 1;
        }
      });
      return names;
    }
    // Keep every place that matches as well as the single best one: the same
    // stop can be published under several names (大剧院地铁站C口 / 大剧院地铁口).
    var best = -1;
    Object.keys(PLACES).forEach(function (name) {
      var sc = matchScore(PLACES[name], query);
      if (sc > best) best = sc;
    });
    if (best > 0) {
      Object.keys(PLACES).forEach(function (name) {
        if (matchScore(PLACES[name], query) === best) names[name] = 1;
      });
    }
    return names;
  }

  // Does a place (or any of a line's extra stops) match the filter?
  function stopMatches(name, extraStops, filter) {
    if (!filter) return true;
    if (filter[name]) return true;
    for (var i = 0; i < (extraStops || []).length; i++) {
      if (filter[extraStops[i]]) return true;
    }
    var p = PLACES[name];
    if (!p) return false;
    for (var key in filter) {
      var fp = PLACES[key];
      if (fp && fp.city && fp.city === p.city && META.gbaCities.indexOf(fp.city) >= 0) return true;
    }
    return false;
  }

  // ---- state ---------------------------------------------------------------
  var state = {
    date: ymd(new Date()),
    from: '', to: '', kind: 'all', port: 'all', op: '',
    maxPrice: '', sort: 'time', city: ''
  };

  var filtered = [];
  var expanded = {};

  // ---- UI bootstrap --------------------------------------------------------
  function initPorts() {
    var seen = {};
    ROUTES.forEach(function (r) { seen[r.portName] = r.port; });
    Object.keys(seen).forEach(function (nm) {
      var o = document.createElement('option');
      o.value = seen[nm]; o.textContent = nm;
      $('portInput').appendChild(o);
    });
  }
  function initOperators() {
    var seen = {};
    ROUTES.forEach(function (r) { if (r.operator) seen[r.operator] = 1; });
    $('opList').innerHTML = Object.keys(seen).sort().map(function (nm) {
      return '<option value="' + esc(nm) + '"></option>';
    }).join('');
  }
  function initChips() {
    var box = $('cityChips');
    META.gbaCities.forEach(function (c) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'chip'; b.textContent = c;
      b.dataset.city = c;
      b.addEventListener('click', function () {
        state.city = (state.city === c) ? '' : c;
        $('toInput').value = state.city;
        Array.prototype.forEach.call(box.querySelectorAll('.chip'), function (x) {
          x.classList.toggle('on', x.dataset.city === state.city);
        });
        render();
      });
      box.appendChild(b);
    });
  }

  // ---- autocomplete --------------------------------------------------------
  function wireAutocomplete(inputId, listId, onPick) {
    var input = $(inputId), list = $(listId), active = -1, items = [];

    function close() { list.hidden = true; list.innerHTML = ''; active = -1; input.setAttribute('aria-expanded', 'false'); }
    function open() { list.hidden = false; input.setAttribute('aria-expanded', 'true'); }

    function paint() {
      if (!items.length) {
        list.innerHTML = '<li class="s-empty">没有符合的地点</li>';
        open();
        return;
      }
      list.innerHTML = items.map(function (it, i) {
        return '<li role="option" data-i="' + i + '"' + (i === active ? ' class="active"' : '') + '>' +
          '<span class="s-name">' + esc(it.place.name) + '</span>' +
          '<span class="s-py">' + esc(it.place.py) + '</span>' +
          '<span class="s-init">' + esc(it.place.init) + '</span>' +
          '<span class="s-city">' + esc(it.isCity ? it.place.city + '（全部）' : (it.place.city || '')) + '</span>' +
          '</li>';
      }).join('');
      open();
    }

    input.addEventListener('input', function () {
      var q = input.value.trim();
      items = searchPlaces(q, 14);
      active = items.length ? 0 : -1;
      paint();
    });
    input.addEventListener('focus', function () {
      if (input.value.trim()) { items = searchPlaces(input.value.trim(), 14); active = 0; paint(); }
    });
    input.addEventListener('blur', function () { setTimeout(close, 160); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!items.length) return;
        active += (e.key === 'ArrowDown' ? 1 : -1);
        if (active < 0) active = items.length - 1;
        if (active >= items.length) active = 0;
        paint();
      } else if (e.key === 'Enter') {
        if (active >= 0 && items[active]) {
          input.value = items[active].place.name;
          close();
          onPick();
        }
      } else if (e.key === 'Escape') { close(); }
    });
    list.addEventListener('mousedown', function (e) {
      var li = e.target.closest('li[data-i]');
      if (!li) return;
      e.preventDefault();
      input.value = items[+li.dataset.i].place.name;
      close();
      onPick();
    });
    return { close: close };
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // ---- filtering -----------------------------------------------------------
  function compute() {
    var date = parseYmd(state.date);
    var fromF = resolveFilter(state.from);
    var toF = resolveFilter(state.to);
    // "澳门" selects every coach that serves a Macau border crossing
    var macauMode = state.city === '澳门';
    if (!macauMode && toF) {
      var keys = Object.keys(toF);
      if (keys.length === 1 && norm(keys[0]) === norm('澳门')) { macauMode = true; toF = null; }
    }
    var now = new Date();
    var isToday = state.date === ymd(now);
    var nowMin = now.getHours() * 60 + now.getMinutes();

    var out = [];
    ROUTES.forEach(function (r) {
      if (state.kind !== 'all' && r.kind !== state.kind) return;
      if (state.port !== 'all' && r.port !== state.port) return;
      if (state.op && norm(state.op) !== 'all' && norm(r.operator).indexOf(norm(state.op)) < 0) return;
      if (state.city === '澳门' && !r.macau) return;
      if (fromF && !stopMatches(r.origin, r.originStops, fromF)) return;
      if (macauMode) { if (!r.macau) return; }
      else if (toF && !stopMatches(r.destination, r.destinationStops, toF)) return;

      var fare = fmtFare(r);
      if (state.maxPrice !== '' && fare.num !== null && fare.num > (+state.maxPrice)) return;

      var svc = serviceFor(r, date);
      var deps = svc.deps, win = svc.window;
      var next = null;
      for (var i = 0; i < deps.length; i++) {
        if (isToday && deps[i] < nowMin) continue;
        next = deps[i]; break;
      }
      var tripCount = null;
      var tm = (r.trips || '').match(/(\d+)\s*班/);
      if (tm) tripCount = +tm[1];
      out.push({
        r: r, deps: deps, next: next, fare: fare, window: win, tripCount: tripCount,
        first: deps.length ? deps[0] : (win ? win.from : null),
        last: deps.length ? deps[deps.length - 1] : (win ? win.to : null)
      });
    });

    // sort
    out.sort(function (a, b) {
      switch (state.sort) {
        case 'price':
          var av = a.fare.num === null ? Infinity : a.fare.num;
          var bv = b.fare.num === null ? Infinity : b.fare.num;
          if (av !== bv) return av - bv;
          return a.r.destination.localeCompare(b.r.destination, 'zh-HK');
        case 'dest':
          return a.r.destination.localeCompare(b.r.destination, 'zh-HK');
        case 'trips':
          return b.deps.length - a.deps.length;
        default:
          var af = a.first === null ? 9999 : a.first;
          var bf = b.first === null ? 9999 : b.first;
          if (af !== bf) return af - bf;
          return a.r.destination.localeCompare(b.r.destination, 'zh-HK');
      }
    });
    return out;
  }

  // ---- rendering -----------------------------------------------------------
  function regionClass(region) {
    if (region === 'hongkong') return 'hk';
    if (region === 'macau') return 'mo';
    if (region === 'shenzhen') return 'sz';
    return '';
  }

  function render() {
    filtered = compute();
    $('resultCount').textContent = '找到 ' + filtered.length + ' 条班次线路';
    var parts = [];
    parts.push('日期 ' + state.date + ' ' + DOW_CN[parseYmd(state.date).getDay()]);
    var hol = holidayOf(state.date);
    if (hol) parts.push('公众假期：' + hol);
    parts.push('共 ' + ROUTES.length + ' 条线路在数据库中');
    $('resultSub').textContent = parts.join(' · ');

    var tbody = $('rows');
    tbody.innerHTML = filtered.map(function (x, i) {
      return rowHtml(x, i);
    }).join('');
    $('emptyMsg').hidden = filtered.length > 0;
    $('tableWrap').hidden = filtered.length === 0;

    Array.prototype.forEach.call(tbody.querySelectorAll('.detail-btn'), function (b) {
      b.addEventListener('click', function () {
        var id = b.dataset.id;
        expanded[id] = !expanded[id];
        render();
      });
    });
  }

  function rowHtml(x, i) {
    var r = x.r;
    var timeMain, timeAlt;
    if (x.deps.length) {
      timeMain = fmtMin(x.deps[0]) + ' – ' + fmtMin(x.deps[x.deps.length - 1]);
      timeAlt = x.deps.length + ' 班';
    } else if (x.window) {
      timeMain = fmtMin(x.window.from) + ' – ' + fmtMin(x.window.to);
      timeAlt = '首末班' + (x.tripCount ? ' · 约 ' + x.tripCount + ' 班' : '');
    } else {
      timeMain = '—';
      timeAlt = r.serviceRaw ? r.serviceRaw.slice(0, 26) : '';
    }
    var nextBadge = '';
    if (x.deps.length && x.next !== null && x.next !== undefined) {
      nextBadge = '<span class="next-badge">下一班 ' + fmtMin(x.next) + '</span>';
    } else if (!x.deps.length && x.window) {
      nextBadge = '<span class="next-badge soft">首班 ' + fmtMin(x.window.from) + '</span>';
    }
    var fareHtml;
    if (x.fare.num === null && x.fare.main === '—') {
      fareHtml = '<span class="fare-none">' + esc(r.fareRaw || '—') + '</span>';
    } else {
      fareHtml = '<div class="fare-main ' + (r.currency === 'HKD' ? 'hkd' : '') + '">' + esc(x.fare.main) + '</div>' +
        (x.fare.alt ? '<div class="fare-alt">' + esc(x.fare.alt) + '</div>' : '');
    }
    var opTags = '';
    opTags += '<span class="tag ' + (r.kind === 'coach' ? 'coach' : (r.kind === 'city_coach' ? 'city' : 'cross')) + '">' + esc(r.kindLabel) + '</span>';
    if (r.suspended) opTags += '<span class="tag susp">停运</span>';
    if (r.macau) opTags += '<span class="tag mo">经澳门</span>';

    var extra = '';
    if (r.originStops && r.originStops.length > 1) {
      extra = '<div class="route-sub">深圳上车：' + esc(r.originStops.join('、')) + '</div>';
    }

    var html =
      '<tr>' +
      '<td class="c-time">' + nextBadge +
      '<div class="time-main">' + esc(timeMain) + '</div>' +
      (timeAlt ? '<div class="time-alt">' + esc(timeAlt) + '</div>' : '') + '</td>' +
      '<td class="c-route"><div><span class="route-arrow">' + esc(r.origin) + '</span> → <span class="route-arrow">' + esc(r.destination) + '</span></div>' +
      '<div class="route-sub">' + esc(r.portName) + (r.no ? ' · 序号 ' + r.no : '') + '</div>' + extra + '</td>' +
      '<td class="c-city"><span class="city-badge ' + regionClass(r.region) + '">' + esc(r.city || '—') + '</span></td>' +
      '<td class="c-fare">' + fareHtml + '</td>' +
      '<td class="c-op"><div class="op-name">' + opTags + esc(r.operator) + '</div>' +
      '<div class="op-meta">' + (r.wechat ? '公众号 ' + esc(r.wechat) : '') + (r.phone ? ' · ' + esc(r.phone) : '') + '</div></td>' +
      '<td class="c-more"><button class="detail-btn" data-id="' + r.id + '" aria-label="詳情">' + (expanded[r.id] ? '▲' : '▼') + '</button></td>' +
      '</tr>';

    if (expanded[r.id]) html += detailHtml(x);
    return html;
  }

  function detailHtml(x) {
    var r = x.r;
    var deps = x.deps.length
      ? x.deps.map(function (t) { return '<span class="dep">' + fmtMin(t) + '</span>'; }).join('')
      : (x.window
        ? '<span class="dep">首班 ' + fmtMin(x.window.from) + '</span><span class="dep">尾班 ' + fmtMin(x.window.to) + '</span>'
        : '<span class="dep">按原表公布</span>');
    var kv = [];
    kv.push('<dt>班次原文</dt><dd style="font-weight:400">' + esc(r.serviceRaw || '—') + '</dd>');
    if (r.originStops && r.originStops.length > 1)
      kv.push('<dt>深圳上车站点</dt><dd style="font-weight:400">' + esc(r.originStops.join('、')) + '</dd>');
    if (r.destinationStops && r.destinationStops.length > 1)
      kv.push('<dt>落车站点</dt><dd style="font-weight:400">' + esc(r.destinationStops.join('、')) + '</dd>');
    if (r.destinationDetail) kv.push('<dt>区域</dt><dd>' + esc(r.destinationDetail) + '</dd>');
    if (r.originArea) kv.push('<dt>出发片区</dt><dd>' + esc(r.originArea) + '</dd>');
    if (r.duration) kv.push('<dt>车程</dt><dd>' + esc(r.duration) + '</dd>');
    if (r.trips) kv.push('<dt>出境总班次</dt><dd>' + esc(r.trips) + '</dd>');
    if (r.via) kv.push('<dt>途經</dt><dd style="font-weight:400">' + esc(r.via) + '</dd>');
    if (r.destinationDetail && r.destinationDetail !== r.destination)
      kv.push('<dt>終點站</dt><dd>' + esc(r.destinationDetail) + '</dd>');
    if (r.distanceKm) kv.push('<dt>里程</dt><dd>' + r.distanceKm + ' 公里</dd>');
    if (r.durationH) kv.push('<dt>车程</dt><dd>约 ' + r.durationH + ' 小时</dd>');
    if (r.bay) kv.push('<dt>发车车位</dt><dd>' + esc(r.bay) + '</dd>');
    kv.push('<dt>运营商</dt><dd>' + esc(r.operator) + '</dd>');
    if (r.wechat) kv.push('<dt>查询公众号</dt><dd>' + esc(r.wechat) + '</dd>');
    if (r.phone) kv.push('<dt>咨询电话</dt><dd>' + esc(r.phone) + '</dd>');
    kv.push('<dt>资料日期</dt><dd>' + esc(r.asOf) + '</dd>');

    var remark = '';
    if (r.remark) {
      remark = '<div class="remark' + (r.suspended ? ' susp' : '') + '">' + esc(r.remark) + '</div>';
    }

    return '<tr class="detail-row"><td colspan="6"><div class="detail">' +
      '<div><h4>' + esc(state.date) + ' 出发班次</h4><div class="dep-list">' + deps + '</div></div>' +
      '<div><h4>详细资料</h4><dl class="kv">' + kv.join('') + '</dl></div>' +
      (remark ? '<div style="grid-column:1/-1">' + remark + '</div>' : '') +
      '</div></td></tr>';
  }

  // ---- date label ----------------------------------------------------------
  function renderDayTag() {
    var d = parseYmd(state.date);
    var dow = d.getDay();
    var hol = holidayOf(state.date);
    var txt = DOW_CN[dow];
    if (dow === 0 || dow === 6) txt = '<span class="weekend">' + txt + '</span>';
    if (hol) txt += '<span class="holiday">公众假期 · ' + esc(hol.split(' ')[0]) + '</span>';
    $('dayTag').innerHTML = txt;
  }

  // ---- url state -----------------------------------------------------------
  function readUrl() {
    var p = new URLSearchParams(location.search);
    if (p.get('d')) state.date = p.get('d');
    if (p.get('from')) state.from = p.get('from');
    if (p.get('to')) state.to = p.get('to');
    if (p.get('kind')) state.kind = p.get('kind');
    if (p.get('port')) state.port = p.get('port');
    if (p.get('op')) state.op = p.get('op');
    if (p.get('price')) state.maxPrice = p.get('price');
    if (p.get('sort')) state.sort = p.get('sort');
    if (p.get('city')) state.city = canonicalCity(p.get('city'));
  }
  function writeUrl() {
    var p = new URLSearchParams();
    p.set('d', state.date);
    if (state.from) p.set('from', state.from);
    if (state.to) p.set('to', state.to);
    if (state.kind !== 'all') p.set('kind', state.kind);
    if (state.port !== 'all') p.set('port', state.port);
    if (state.op !== 'all') p.set('op', state.op);
    if (state.maxPrice !== '') p.set('price', state.maxPrice);
    if (state.sort !== 'time') p.set('sort', state.sort);
    if (state.city) p.set('city', state.city);
    history.replaceState(null, '', '?' + p.toString());
  }

  // ---- wire up -------------------------------------------------------------
  function readInputs() {
    state.date = $('dateInput').value || state.date;
    state.from = $('fromInput').value.trim();
    state.to = $('toInput').value.trim();
    state.kind = $('kindInput').value;
    state.port = $('portInput').value;
    state.op = $('opInput').value;
    state.maxPrice = $('priceInput').value;
    state.sort = $('sortInput').value;
    state.city = canonicalCity($('toInput').value.trim());
    if (state.city && META.gbaCities.indexOf(state.city) >= 0) {
      Array.prototype.forEach.call($('cityChips').querySelectorAll('.chip'), function (x) {
        x.classList.toggle('on', x.dataset.city === state.city);
      });
    }
    renderDayTag();
    render();
    writeUrl();
  }

  function boot() {
    readUrl();
    $('dateInput').value = state.date;
    $('fromInput').value = state.from;
    $('toInput').value = state.to;
    $('kindInput').value = state.kind;
    $('portInput').value = state.port;
    $('opInput').value = state.op;
    $('priceInput').value = state.maxPrice;
    $('sortInput').value = state.sort;

    initPorts(); initOperators(); initChips();

    // a destination that is exactly a city name also drives the city chips
    if (!state.city) state.city = canonicalCity(state.to);
    Array.prototype.forEach.call($('cityChips').querySelectorAll('.chip'), function (x) {
      x.classList.toggle('on', x.dataset.city === state.city);
    });

    wireAutocomplete('fromInput', 'fromSuggest', readInputs);
    wireAutocomplete('toInput', 'toSuggest', function () {
      state.city = canonicalCity($('toInput').value.trim());
      Array.prototype.forEach.call($('cityChips').querySelectorAll('.chip'), function (x) {
        x.classList.toggle('on', x.dataset.city === state.city);
      });
      readInputs();
    });

    $('searchForm').addEventListener('change', readInputs);
    $('searchForm').addEventListener('submit', function (e) { e.preventDefault(); readInputs(); });
    $('sortInput').addEventListener('change', readInputs);
    $('resetBtn').addEventListener('click', function () {
      state.date = ymd(new Date());
      $('dateInput').value = state.date;
      $('fromInput').value = '';
      $('toInput').value = '';
      $('kindInput').value = 'all';
      $('portInput').value = 'all';
      $('opInput').value = '';
      $('priceInput').value = '';
      $('sortInput').value = 'time';
      state.city = '';
      Array.prototype.forEach.call($('cityChips').querySelectorAll('.chip'), function (x) { x.classList.remove('on'); });
      readInputs();
    });

    // footer / meta
    $('dataAsOf').textContent = '更新至 ' + (META.sources[0] ? META.sources[0].asOf : '—');
    $('generatedAt').textContent = META.generated;
    $('totalRoutes').textContent = META.counts.routes;
    $('totalPlaces').textContent = META.counts.places;
    var ul = $('sourceList');
    ul.innerHTML = META.sources.map(function (s) {
      return '<li><strong>' + esc(s.name) + '</strong>（截至 ' + esc(s.asOf) + '） — ' +
        '<a href="' + esc(s.url) + '" target="_blank" rel="noopener">' + esc(s.url) + '</a></li>';
    }).join('');

    renderDayTag();
    render();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
