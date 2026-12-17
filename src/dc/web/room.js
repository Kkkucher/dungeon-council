/* Dungeon Council — 2D-комната текущей локации (над лентой) и спрайтовый атлас.
   План комнаты рисует агент-Художник (POST /api/campaigns/{id}/scene), спрайты — Kenney Tiny Dungeon (CC0).
   Враги, добыча и выходы сверяются с живым состоянием: хиты, павшие, подобранное. Клик подставляет заявку.
   Атлас: нарисованные комнаты — миниатюрой сцены, ненарисованные — каменной коробкой, неизвестные — в тумане. */
(function () {
  'use strict';
  var DC = window.DC = window.DC || {};
  var T = 16, COLS = 12;
  var SHEET = new Image();
  SHEET.src = '/static/assets/tiny-dungeon.png';
  var scenes = {};         // cid → {loc → scene}
  var loaded = {};         // cid → true, когда атлас сцен загружен
  var busy = {};           // "cid:loc" → true, пока Художник рисует
  var errors = {};
  var ents = [], big = false, observer = null;
  var waiting = [];
  SHEET.onload = function () { waiting.splice(0).forEach(function (fn) { fn(); }); };
  function whenSheet(fn) { if (SHEET.complete && SHEET.naturalWidth) { fn(); } else { waiting.push(fn); } }

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }
  function campaign() { return DC.state && DC.state.campaign; }
  function key() { var c = campaign(); return c ? c.id + ':' + c.state.location.id : ''; }
  function sceneOf(c, loc) { return (scenes[c.id] || {})[loc]; }

  async function request(method, url, body) {
    var r = await fetch(url, {method: method, headers: {'Content-Type': 'application/json'},
      body: body ? JSON.stringify(body) : undefined});
    if (!r.ok) { throw new Error(r.status + ' ' + (await r.text()).slice(0, 200)); }
    return r.json();
  }

  var loading = {};
  async function loadAll(c) {
    if (loaded[c.id] || loading[c.id]) { return; }
    loading[c.id] = true;
    try {
      var r = await request('GET', '/api/campaigns/' + encodeURIComponent(c.id) + '/scenes');
      scenes[c.id] = Object.assign(r.scenes || {}, scenes[c.id] || {});
      loaded[c.id] = true;
    } catch (e) { /* повторим при следующем обновлении */ }
    finally { loading[c.id] = false; }
    repaint();
    ensureDrawn();
  }

  function ensureDrawn() {
    var c = campaign(); if (!c || !loaded[c.id]) { return; }
    var k = key();
    if (!sceneOf(c, c.state.location.id) && !busy[k] && !errors[k]) { draw(false); }
  }

  async function draw(force, wish) {
    var c = campaign(); if (!c) { return; }
    var k = key(), loc = c.state.location.id, url = '/api/campaigns/' + encodeURIComponent(c.id) + '/scene';
    if (busy[k]) { return; }
    busy[k] = true; errors[k] = ''; paint();
    try {
      var r = await request('POST', url, {wish: wish || ''});
      scenes[c.id] = scenes[c.id] || {};
      scenes[c.id][loc] = r.scene; errors[k] = r.error || '';
    } catch (e) { errors[k] = e.message; }
    finally { busy[k] = false; repaint(); }
  }

  // ---------- рендер сцены в canvas (общий для комнаты и атласа) ----------
  function exitCell(e, sc) {
    return {n: [e.pos + 1, 0], s: [e.pos + 1, sc.height + 1], w: [0, e.pos + 1], e: [sc.width + 1, e.pos + 1]}[e.side];
  }

  function entities(sc, loc) {
    var out = [], enemies = {};
    (loc.enemies || []).forEach(function (e) { enemies[e.id] = e; });
    sc.exits.forEach(function (e) {
      var p = exitCell(e, sc);
      out.push({type: 'exit', gx: p[0], gy: p[1], tile: e.tile, tip: 'Выход: ' + e.title, act: 'Иду в локацию «' + e.title + '»'});
    });
    sc.objects.forEach(function (o) {
      var t = o.tiles || [[o.tile]];
      out.push({type: 'object', gx: o.x + 1, gy: o.y + 1, tile: o.tile, tiles: t, w: t[0].length, h: t.length,
        tip: o.label, act: 'Осматриваю: ' + o.label});
    });
    sc.loot.forEach(function (l) {
      if ((loc.loot || {})[l.item] > 0) {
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
      } else if (c.kind === 'enemy') { return; }
      else { tip = c.name; act = 'Говорю с ' + c.name; }
      out.push({type: c.kind, gx: c.x + 1, gy: c.y + 1, tile: c.tile, tip: tip, act: act, en: en, dead: dead});
    });
    return out;
  }

  function tiles(ctx) {
    return function (i, gx, gy, a) {
      ctx.globalAlpha = a == null ? 1 : a;
      ctx.drawImage(SHEET, (i % COLS) * T, Math.floor(i / COLS) * T, T, T, gx * T, gy * T, T, T);
      ctx.globalAlpha = 1;
    };
  }

  function paintRoom(ctx, gw, gh, floorTile, wallTile, floorKind, seed) {
    var tile = tiles(ctx);
    for (var y = 0; y < gh; y++) {
      for (var x = 0; x < gw; x++) {
        var wall = x === 0 || y === 0 || x === gw - 1 || y === gh - 1;
        tile(wall ? wallTile : floorTile, x, y);
        var h = ((x * 73856093) ^ (y * 19349663) ^ (seed * 83492791)) >>> 0;
        if (!wall && h % 9 === 0) { tile(floorKind === 'sand' ? 49 + (h >> 4) % 3 : [12, 24][(h >> 4) % 2], x, y, 0.55); }
      }
    }
  }

  var DIRS = {n: [0, -1], s: [0, 1], w: [-1, 0], e: [1, 0]};
  var MARGIN = 2; // тайлов вокруг комнаты под коридоры выходов (только в большой комнате)

  /* Нарисовать сцену в canvas. hud — большая комната: полоски хитов, крестики, коридоры выходов с подписями. */
  function paintScene(cv, sc, loc, hud) {
    var off = hud ? MARGIN : 0;
    var gw = sc.width + 2, gh = sc.height + 2;
    cv.width = (gw + 2 * off) * T; cv.height = (gh + 2 * off) * T;
    var ctx = cv.getContext('2d'); ctx.imageSmoothingEnabled = false;
    var tile = tiles(ctx);
    var labels = [];
    if (off) {
      var c = campaign(), world = c && c.world ? c.world.locations || {} : {};
      ctx.save(); ctx.translate(off * T, off * T);
      sc.exits.forEach(function (e) {
        var p = exitCell(e, sc), d = DIRS[e.side];
        for (var k = 1; k <= off; k++) {
          tile(sc.floor_tile, p[0] + d[0] * k, p[1] + d[1] * k, 1 - 0.28 * k);
          ctx.fillStyle = 'rgba(15,12,10,' + (0.12 * k) + ')';
          ctx.fillRect((p[0] + d[0] * k) * T, (p[1] + d[1] * k) * T, T, T);
        }
        var target = world[e.to] || {};
        labels.push({gx: p[0] + d[0] * off + off + 0.5, gy: p[1] + d[1] * off + off + 0.5, side: e.side,
          title: e.title, locked: !!target.locked_by});
      });
      ctx.restore();
      ctx.save(); ctx.translate(off * T, off * T);
    }
    paintRoom(ctx, gw, gh, sc.floor_tile, sc.wall_tile, sc.floor, sc.width);
    var list = entities(sc, loc);
    list.forEach(function (it) {
      var px = it.gx * T, py = it.gy * T;
      if (it.type === 'exit') { tile(sc.floor_tile, it.gx, it.gy); tile(it.tile, it.gx, it.gy); return; }
      if (it.type === 'loot') { ctx.fillStyle = 'rgba(255,210,90,.35)'; ctx.fillRect(px + 1, py + 1, T - 2, T - 2); }
      if (it.type === 'hero' && hud) {
        ctx.fillStyle = 'rgba(127,176,105,.45)'; ctx.beginPath();
        ctx.ellipse(px + 8, py + 14, 6, 2.5, 0, 0, 7); ctx.fill();
      }
      if (it.type === 'hero' && !hud) { return; } // на атласе героя показывает звезда текущей комнаты
      if (it.tiles) {
        it.tiles.forEach(function (row, dy) { row.forEach(function (t, dx) { tile(t, it.gx + dx, it.gy + dy); }); });
        return;
      }
      tile(it.tile, it.gx, it.gy, it.dead ? 0.35 : 1);
      if (hud && it.en && !it.dead) {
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
    if (off) { ctx.restore(); }
    list.forEach(function (it) { it.gx += off; it.gy += off; });
    cv._labels = labels;
    return list;
  }

  // ---------- большая комната над лентой ----------
  function fitCanvas(cv, sc) {
    var box = cv.parentElement; if (!box.clientWidth) { return false; }
    var gw = cv.width / T, gh = cv.height / T;
    var fit = Math.min((box.clientWidth - 8) / (gw * T), (box.clientHeight - 8) / (gh * T), big ? 8 : 6);
    var s = Math.max(0.5, Math.floor(fit * 4) / 4); // шаг 0.25: заполняем место, пиксели остаются чёткими
    cv._scale = s;
    cv.style.width = (gw * T * s) + 'px'; cv.style.height = (gh * T * s) + 'px';
    placeLabels(cv);
    return true;
  }

  function placeLabels(cv) {
    var box = cv.parentElement;
    box.querySelectorAll('.room-exit').forEach(function (n) { n.remove(); });
    var s = cv._scale || 1, br = box.getBoundingClientRect(), cr = cv.getBoundingClientRect();
    (cv._labels || []).forEach(function (l) {
      var el = document.createElement('span');
      el.className = 'room-exit' + (l.locked ? ' locked' : '');
      el.textContent = (l.side === 'w' ? '← ' : l.side === 'n' ? '↑ ' : '') + l.title + (l.locked ? ' · заперто' : '') +
        (l.side === 'e' ? ' →' : l.side === 's' ? ' ↓' : '');
      el.style.left = (cr.left - br.left + l.gx * T * s) + 'px';
      el.style.top = (cr.top - br.top + l.gy * T * s) + 'px';
      el.style.transform = l.side === 'w' ? 'translate(-100%, -50%)' : l.side === 'e' ? 'translate(0, -50%)' : 'translate(-50%, -50%)';
      box.appendChild(el);
      // не даём подписи уйти за край окна комнаты
      var r = el.getBoundingClientRect(), dx = 0;
      if (r.left < br.left + 4) { dx = br.left + 4 - r.left; }
      if (r.right > br.right - 4) { dx = br.right - 4 - r.right; }
      if (dx) { el.style.left = (parseFloat(el.style.left) + dx) + 'px'; }
    });
  }

  function hit(cv, ev) {
    var r = cv.getBoundingClientRect(), s = cv._scale || 1;
    var gx = Math.floor((ev.clientX - r.left) / (T * s)), gy = Math.floor((ev.clientY - r.top) / (T * s));
    var found = ents.filter(function (e) {
      return gx >= e.gx && gx < e.gx + (e.w || 1) && gy >= e.gy && gy < e.gy + (e.h || 1);
    });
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
    if (btn) { btn.onclick = function () { draw(true, wish ? wish.value.trim() : ''); }; }
    if (wish) { wish.onkeydown = function (e) { if (e.key === 'Enter') { draw(true, wish.value.trim()); } }; }
    var exp = root.querySelector('[data-room-expand]');
    if (exp) { exp.onclick = function () { big = !big; paint(); }; }
    var map = root.querySelector('[data-room-map]');
    if (map) { map.onclick = function () { var c = campaign(); if (c && DC.map) { DC.map.open(c.world, c.state); } }; }
  }

  function paint() {
    var root = document.getElementById('room'); var c = campaign();
    if (!root || !c) { return; }
    var k = key(), sc = sceneOf(c, c.state.location.id);
    var status = busy[k] ? 'Художник рисует комнату…' : (errors[k] || (sc && sc.caption) || '');
    root.classList.toggle('room-big', big);
    root.innerHTML =
      '<div class="room-head"><span class="eyebrow">' + esc(c.state.location.title) + '</span>' +
        '<span class="room-status">' + esc(status) + '</span>' +
        '<span class="room-actions">' +
          '<input class="room-wish" maxlength="500" placeholder="Пожелания к комнате">' +
          '<button type="button" class="link-button" data-room-redraw' + (busy[k] ? ' disabled' : '') + '>Перерисовать</button>' +
          '<button type="button" class="link-button" data-room-map>Карта</button>' +
          (sc ? '<button type="button" class="link-button" data-room-expand>' + (big ? 'Свернуть' : 'Развернуть') + '</button>' : '') +
        '</span></div>' +
      '<div class="room-view">' + (sc ? '<canvas></canvas>' : '<div class="room-empty">' +
        (busy[k] ? 'Художник рисует комнату…' : 'Комната ещё не нарисована') + '</div>') +
        '<div class="room-tip" hidden></div></div>';
    if (sc) {
      var cv = root.querySelector('canvas');
      whenSheet(function () {
        ents = paintScene(cv, sc, c.state.location, true);
        fitCanvas(cv, sc);
      });
      if (window.ResizeObserver) {
        if (observer) { observer.disconnect(); }
        observer = new ResizeObserver(function () { fitCanvas(cv, sc); });
        observer.observe(cv.parentElement);
      }
    }
    bind(root);
  }

  // ---------- атлас: спрайты в прямоугольниках комнат ----------
  var thumbs = {};  // "cid:loc:sig" → dataURL
  function thumbFor(c, id, loc, visited) {
    var sc = sceneOf(c, id);
    var sig = sc ? 's' + (sc.objects.length) + ':' + JSON.stringify(loc.loot || {}) + ':' +
      (loc.enemies || []).map(function (e) { return e.hp; }).join(',') : (visited ? 'v' : 'u');
    var k = c.id + ':' + id + ':' + sig;
    if (thumbs[k]) { return thumbs[k]; }
    var cv = document.createElement('canvas');
    if (sc) { paintScene(cv, sc, loc, false); }
    else {
      var gw = 12, gh = 8; cv.width = gw * T; cv.height = gh * T;
      var ctx = cv.getContext('2d'); ctx.imageSmoothingEnabled = false;
      var outdoor = /outdoor|street|yard|двор|улиц/i.test((loc.kind || '') + ' ' + (loc.title || ''));
      paintRoom(ctx, gw, gh, outdoor ? 48 : 0, outdoor ? 57 : 40, outdoor ? 'sand' : 'dirt', id.length);
      if (!visited) { ctx.fillStyle = 'rgba(15,12,10,.62)'; ctx.fillRect(0, 0, cv.width, cv.height); }
    }
    thumbs[k] = cv.toDataURL('image/png');
    return thumbs[k];
  }

  function decorate(container) {
    var c = campaign(); if (!c || !container) { return; }
    loadAll(c);
    whenSheet(function () {
      var world = c.world, visited = c.state.visited || [];
      container.querySelectorAll('svg g[data-room]').forEach(function (g) {
        if (g.querySelector('image.room-art')) { return; }
        var id = g.getAttribute('data-room'), rect = g.querySelector('rect.room-rect');
        var loc = id === c.state.location.id ? c.state.location : world.locations[id];
        if (!rect || !loc) { return; }
        var img = document.createElementNS('http://www.w3.org/2000/svg', 'image');
        img.setAttribute('class', 'room-art');
        ['x', 'y', 'width', 'height'].forEach(function (a) { img.setAttribute(a, rect.getAttribute(a)); });
        img.setAttribute('preserveAspectRatio', 'xMidYMid slice');
        img.setAttribute('href', thumbFor(c, id, loc, visited.indexOf(id) >= 0));
        var clipId = 'clip-' + id.replace(/[^a-z0-9_-]/gi, '') + '-' + Math.random().toString(36).slice(2, 7);
        var clip = document.createElementNS('http://www.w3.org/2000/svg', 'clipPath');
        clip.setAttribute('id', clipId);
        var cr = rect.cloneNode(); cr.removeAttribute('class'); clip.appendChild(cr);
        g.insertBefore(clip, g.firstChild);
        img.setAttribute('clip-path', 'url(#' + clipId + ')');
        rect.after(img);
      });
      container.classList.add('map-art');
    });
  }

  function repaint() {
    paint();
    document.querySelectorAll('.scene-map, #map-canvas').forEach(function (el) {
      el.querySelectorAll('image.room-art, clipPath').forEach(function (n) { n.remove(); });
      decorate(el);
    });
  }

  /* Вызывается при каждом обновлении состояния (panels.scene). */
  function render() {
    var c = campaign(); if (!c) { return; }
    loadAll(c);
    paint();
    ensureDrawn();
  }

  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && big) { big = false; paint(); } });

  DC.room = {render: render, decorate: decorate};
})();
