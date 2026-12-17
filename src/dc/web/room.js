/* Dungeon Council — 2D-комната текущей локации.
   План рисует агент-Художник (POST /api/campaigns/{id}/scene), спрайты — Kenney Tiny Dungeon (CC0).
   Враги, добыча и выходы сверяются с живым состоянием: хиты, павшие, подобранное. Клик подставляет заявку. */
(function () {
  'use strict';
  var DC = window.DC = window.DC || {};
  var T = 16, COLS = 12;
  var SHEET = new Image();
  SHEET.src = '/static/assets/tiny-dungeon.png';
  var cache = {};          // "cid:loc" → scene
  var busy = {};           // "cid:loc" → true, пока Художник рисует
  var errors = {};
  var ents = [], big = false, observer = null;

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }
  function campaign() { return DC.state && DC.state.campaign; }
  function key() { var c = campaign(); return c ? c.id + ':' + c.state.location.id : ''; }

  async function request(method, url, body) {
    var r = await fetch(url, {method: method, headers: {'Content-Type': 'application/json'},
      body: body ? JSON.stringify(body) : undefined});
    if (!r.ok) { throw new Error(r.status + ' ' + (await r.text()).slice(0, 200)); }
    return r.json();
  }

  async function load(force, wish) {
    var c = campaign(); if (!c) { return; }
    var k = key(), url = '/api/campaigns/' + encodeURIComponent(c.id) + '/scene';
    if (busy[k]) { return; }
    busy[k] = true; errors[k] = ''; paint();
    try {
      var sc = force ? null : (await request('GET', url)).scene;
      if (!sc) {
        var r = await request('POST', url, {wish: wish || ''});
        sc = r.scene; errors[k] = r.error || '';
      }
      cache[k] = sc;
    } catch (e) { errors[k] = e.message; }
    finally { busy[k] = false; paint(); }
  }

  function exitCell(e, sc) {
    return {n: [e.pos + 1, 0], s: [e.pos + 1, sc.height + 1], w: [0, e.pos + 1], e: [sc.width + 1, e.pos + 1]}[e.side];
  }

  function entities(sc, st) {
    var out = [], enemies = {};
    (st.location.enemies || []).forEach(function (e) { enemies[e.id] = e; });
    sc.exits.forEach(function (e) {
      var p = exitCell(e, sc);
      out.push({type: 'exit', gx: p[0], gy: p[1], tile: e.tile, tip: 'Выход: ' + e.title, act: 'Иду в локацию «' + e.title + '»'});
    });
    sc.objects.forEach(function (o) {
      out.push({type: 'object', gx: o.x + 1, gy: o.y + 1, tile: o.tile, tip: o.label, act: 'Осматриваю: ' + o.label});
    });
    sc.loot.forEach(function (l) {
      if ((st.location.loot || {})[l.item] > 0) {
        out.push({type: 'loot', gx: l.x + 1, gy: l.y + 1, tile: l.tile, tip: 'Добыча: ' + l.item, act: 'Подбираю ' + l.item});
      }
    });
    sc.creatures.forEach(function (c) {
      var en = enemies[c.ref], dead = en && en.hp <= 0, tip, act = '';
      if (c.kind === 'hero') { tip = c.name + ' (вы)'; }
      else if (en) {
        tip = en.name + ' · ' + en.hp + '/' + en.hp_max + ' хитов · КД ' + en.ac + (dead ? ' · повержен' : '') +
          ((en.conditions || []).length ? ' · ' + en.conditions.join(', ') : '');
        act = dead ? 'Обыскиваю тело: ' + en.name : 'Атакую ' + en.name;
      } else if (c.kind === 'enemy') { return; } // враг ушёл из состояния — не рисуем
      else { tip = c.name; act = 'Говорю с ' + c.name; }
      out.push({type: c.kind, gx: c.x + 1, gy: c.y + 1, tile: c.tile, tip: tip, act: act, en: en, dead: dead});
    });
    return out;
  }

  function draw(cv, sc, st) {
    var gw = sc.width + 2, gh = sc.height + 2, box = cv.parentElement;
    if (!box.clientWidth) { return; } // вкладка скрыта — нарисуем, когда появится размер
    var maxH = box.clientHeight > 150 ? box.clientHeight - 2 : Infinity;
    var fit = Math.min((box.clientWidth - 2) / (gw * T), maxH / (gh * T), big ? 8 : 4);
    var scale = fit >= 2 ? Math.floor(fit) : Math.max(fit, 0.5);
    cv._scale = scale;
    cv.width = gw * T; cv.height = gh * T;
    cv.style.width = (gw * T * scale) + 'px'; cv.style.height = (gh * T * scale) + 'px';
    var ctx = cv.getContext('2d'); ctx.imageSmoothingEnabled = false;
    function tile(i, gx, gy, a) {
      ctx.globalAlpha = a == null ? 1 : a;
      ctx.drawImage(SHEET, (i % COLS) * T, Math.floor(i / COLS) * T, T, T, gx * T, gy * T, T, T);
      ctx.globalAlpha = 1;
    }
    for (var y = 0; y < gh; y++) {
      for (var x = 0; x < gw; x++) {
        var wall = x === 0 || y === 0 || x === gw - 1 || y === gh - 1;
        tile(wall ? sc.wall_tile : sc.floor_tile, x, y);
        var h = ((x * 73856093) ^ (y * 19349663) ^ (sc.width * 83492791)) >>> 0;
        if (!wall && h % 9 === 0) { tile(sc.floor === 'sand' ? 49 + (h >> 4) % 3 : [12, 24][(h >> 4) % 2], x, y, 0.55); }
      }
    }
    ents = entities(sc, st);
    ents.forEach(function (it) {
      var px = it.gx * T, py = it.gy * T;
      if (it.type === 'exit') { tile(sc.floor_tile, it.gx, it.gy); tile(it.tile, it.gx, it.gy); return; }
      if (it.type === 'loot') { ctx.fillStyle = 'rgba(255,210,90,.35)'; ctx.fillRect(px + 1, py + 1, T - 2, T - 2); }
      if (it.type === 'hero') {
        ctx.fillStyle = 'rgba(127,176,105,.45)'; ctx.beginPath();
        ctx.ellipse(px + 8, py + 14, 6, 2.5, 0, 0, 7); ctx.fill();
      }
      tile(it.tile, it.gx, it.gy, it.dead ? 0.35 : 1);
      if (it.en && !it.dead) {
        var p = Math.max(0, it.en.hp / it.en.hp_max);
        ctx.fillStyle = '#000'; ctx.fillRect(px + 2, py, 12, 2);
        ctx.fillStyle = '#e0533f'; ctx.fillRect(px + 2, py, Math.ceil(12 * p), 2);
      }
      if (it.dead) {
        ctx.strokeStyle = '#d1603d'; ctx.lineWidth = 1; ctx.beginPath();
        ctx.moveTo(px + 4, py + 4); ctx.lineTo(px + 12, py + 12);
        ctx.moveTo(px + 12, py + 4); ctx.lineTo(px + 4, py + 12); ctx.stroke();
      }
    });
  }

  function hit(cv, ev) {
    var r = cv.getBoundingClientRect();
    var s = cv._scale || 1;
    var gx = Math.floor((ev.clientX - r.left) / (T * s)), gy = Math.floor((ev.clientY - r.top) / (T * s));
    var found = ents.filter(function (e) { return e.gx === gx && e.gy === gy; });
    return found[found.length - 1];
  }

  function bind(root) {
    var cv = root.querySelector('canvas'), tip = root.querySelector('.room-tip');
    if (cv) {
      cv.onmousemove = function (ev) {
        var h = hit(cv, ev); tip.hidden = !h; if (!h) { return; }
        var r = root.querySelector('.room-view').getBoundingClientRect();
        tip.textContent = h.tip + (h.act ? ' · клик — заявка' : '');
        tip.style.left = Math.max(0, Math.min(ev.clientX - r.left + 12, r.width - tip.offsetWidth - 4)) + 'px';
        tip.style.top = (ev.clientY - r.top + 14) + 'px';
        cv.style.cursor = h.act ? 'pointer' : 'default';
      };
      cv.onmouseleave = function () { tip.hidden = true; };
      cv.onclick = function (ev) {
        var h = hit(cv, ev), input = document.getElementById('action');
        if (h && h.act && input) {
          if (big) { big = false; paint(); }
          input.value = h.act; input.focus(); input.dispatchEvent(new Event('input'));
        }
      };
    }
    var btn = root.querySelector('[data-room-redraw]'), wish = root.querySelector('.room-wish');
    if (btn) { btn.onclick = function () { load(true, wish ? wish.value.trim() : ''); }; }
    var exp = root.querySelector('[data-room-expand]');
    if (exp) { exp.onclick = function () { big = !big; paint(); }; }
    if (wish) { wish.onkeydown = function (e) { if (e.key === 'Enter') { load(true, wish.value.trim()); } }; }
  }

  function paint() {
    var root = document.getElementById('room'); var c = campaign();
    if (!root || !c) { return; }
    var k = key(), sc = cache[k];
    var status = busy[k] ? 'Художник рисует комнату… (до минуты)' : (errors[k] || (sc && sc.caption) || '');
    root.classList.toggle('room-big', big);
    root.innerHTML =
      '<div class="room-head"><span class="eyebrow">Комната</span><span class="room-status">' + esc(status) + '</span>' +
        (sc ? '<button type="button" class="link-button" data-room-expand>' + (big ? 'Свернуть' : 'Развернуть') + '</button>' : '') +
      '</div>' +
      '<div class="room-view">' + (sc ? '<canvas></canvas>' : '<div class="room-empty">' +
        (busy[k] ? 'Художник рисует комнату…' : 'Комната ещё не нарисована') + '</div>') +
        '<div class="room-tip" hidden></div></div>' +
      '<div class="room-tools"><input class="room-wish" maxlength="500" placeholder="Пожелания к комнате">' +
        '<button type="button" class="link-button" data-room-redraw' + (busy[k] ? ' disabled' : '') + '>Перерисовать</button></div>';
    if (sc) {
      var cv = root.querySelector('canvas');
      if (SHEET.complete && SHEET.naturalWidth) { draw(cv, sc, c.state); }
      else { SHEET.onload = function () { paint(); }; }
      if (window.ResizeObserver) {
        if (observer) { observer.disconnect(); }
        var last = 0;
        observer = new ResizeObserver(function (entries) {
          var w = Math.round(entries[0].contentRect.width);
          if (w && w !== last) { last = w; draw(cv, sc, c.state); }
        });
        observer.observe(cv.parentElement);
      }
    }
    bind(root);
  }

  /* Вызывается из panels.scene(): рисует то, что есть, и при новой локации зовёт Художника. */
  function render() {
    var k = key(); if (!k) { return; }
    paint();
    if (!cache[k] && !busy[k] && !errors[k]) { load(false); }
  }

  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && big) { big = false; paint(); } });

  DC.room = {render: render, html: function () { return '<div class="room" id="room"></div>'; }};
})();
