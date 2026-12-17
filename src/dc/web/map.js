/* Dungeon Council — 2D-атлас: комнаты, ортогональные коридоры, зум и пан. */
(function () {
  'use strict';
  var DC = window.DC = window.DC || {};
  var VIEW_W = 1280, VIEW_H = 760;
  var current = { world: null, state: null, controller: null };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function roomRects(world) {
    var ids = Object.keys(world.locations || {});
    var layout = world.layout || {};
    var out = {};
    var auto = 0;
    ids.forEach(function (id) {
      var l = layout[id] || {};
      var w = Number(l.w) || 210, h = Number(l.h) || 130;
      var x = l.x != null ? Number(l.x) : 80 + (auto % 3) * 340;
      var y = l.y != null ? Number(l.y) : 100 + Math.floor(auto / 3) * 210;
      if (l.x == null || l.y == null) { auto++; }
      out[id] = {id: id, x: x, y: y, w: w, h: h, cx: x + w / 2, cy: y + h / 2};
    });
    return out;
  }

  function shortLines(title, maxChars) {
    var words = String(title || '').split(' '), lines = [], line = '';
    words.forEach(function (word) {
      var next = line ? line + ' ' + word : word;
      if (next.length > maxChars && line) { lines.push(line); line = word; }
      else { line = next; }
    });
    if (line) { lines.push(line); }
    if (lines.length > 2) { lines = [lines[0], lines.slice(1).join(' ').slice(0, maxChars - 1) + '…']; }
    return lines;
  }

  function edgeGeometry(a, b) {
    var dx = b.cx - a.cx, dy = b.cy - a.cy;
    if (Math.abs(dx) >= Math.abs(dy)) {
      var ay = clamp(b.cy, a.y + 22, a.y + a.h - 22);
      var by = clamp(a.cy, b.y + 22, b.y + b.h - 22);
      var sx = dx > 0 ? a.x + a.w : a.x;
      var ex = dx > 0 ? b.x : b.x + b.w;
      var mx = (sx + ex) / 2;
      return {d: 'M' + sx + ' ' + ay + ' H' + mx + ' V' + by + ' H' + ex,
              doorA: [sx, ay], doorB: [ex, by]};
    }
    var ax = clamp(b.cx, a.x + 22, a.x + a.w - 22);
    var bx = clamp(a.cx, b.x + 22, b.x + b.w - 22);
    var sy = dy > 0 ? a.y + a.h : a.y;
    var ey = dy > 0 ? b.y : b.y + b.h;
    var my = (sy + ey) / 2;
    return {d: 'M' + ax + ' ' + sy + ' V' + my + ' H' + bx + ' V' + ey,
            doorA: [ax, sy], doorB: [bx, ey]};
  }

  function lockIcon(x, y) {
    return '<g class="room-lock" transform="translate(' + x + ' ' + y + ')">' +
      '<path d="M3 7V5a4 4 0 0 1 8 0v2" fill="none" stroke="currentColor" stroke-width="1.4"/>' +
      '<rect x="1.5" y="7" width="11" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3"/></g>';
  }
  function chestIcon(x, y) {
    return '<g class="token-loot" transform="translate(' + x + ' ' + y + ')">' +
      '<rect x="0" y="4" width="12" height="8" rx="1" fill="currentColor" opacity=".85"/>' +
      '<path d="M0 7h12M6 7v5" stroke="var(--surface)" stroke-width="1"/></g>';
  }
  function heroStar(x, y) {
    return '<g class="token-hero" transform="translate(' + x + ' ' + y + ')">' +
      '<path d="M0 -9l2.6 6.4L9 0 2.6 2.6 0 9l-2.6-6.4L-9 0l6.4-2.6z" fill="currentColor"/>' +
      '<circle r="11" fill="none" stroke="currentColor" stroke-width="1" opacity=".5"/></g>';
  }

  function board(world, state, options) {
    if (!world) { return ''; }
    options = options || {};
    var rects = roomRects(world);
    var ids = Object.keys(rects);
    var visited = state.visited || [];
    var currentId = state.location && state.location.id;
    var edges = {}, corridors = '', doors = '';
    ids.forEach(function (id) {
      var loc = world.locations[id];
      (loc.exits || []).forEach(function (to) {
        if (!rects[to]) { return; }
        var key = id < to ? id + '|' + to : to + '|' + id;
        if (edges[key]) { return; }
        edges[key] = true;
        var g = edgeGeometry(rects[id], rects[to]);
        var target = world.locations[to] || {};
        var locked = target.locked_by || null;
        corridors += '<path class="map-corridor" d="' + g.d + '"/>';
        doors += '<rect class="map-door" x="' + (g.doorA[0] - 7) + '" y="' + (g.doorA[1] - 3) + '" width="14" height="6" rx="1"/>';
        doors += '<rect class="map-door" x="' + (g.doorB[0] - 7) + '" y="' + (g.doorB[1] - 3) + '" width="14" height="6" rx="1"/>';
        if (locked) { doors += lockIcon(g.doorB[0] + 9, g.doorB[1] - 8); }
      });
    });
    var rooms = ids.map(function (id) {
      var loc = world.locations[id], r = rects[id];
      var cls = 'room';
      if (visited.indexOf(id) >= 0) { cls += ' room-visited'; } else { cls += ' room-unknown'; }
      if (id === currentId) { cls += ' room-current'; }
      if (loc.locked_by) { cls += ' room-locked'; }
      var lines = shortLines(loc.title, Math.max(9, Math.floor(r.w / 9)));
      var labelY = r.cy - (lines.length === 2 ? 7 : 0);
      var label = lines.map(function (line, i) {
        return '<text class="room-label" x="' + r.cx + '" y="' + (labelY + i * 18) + '">' + esc(line) + '</text>';
      }).join('');
      var enemies = (loc.enemies || []).filter(function (e) { return e.hp > 0; });
      var tokens = '';
      if (cls.indexOf('room-unknown') >= 0) {
        tokens += '<rect class="room-hatch" x="' + (r.x + 1) + '" y="' + (r.y + 1) + '" width="' + (r.w - 2) + '" height="' + (r.h - 2) + '" rx="9" fill="url(#map-hatch)"/>';
      }
      enemies.slice(0, 4).forEach(function (e, i) {
        tokens += '<circle class="token-enemy" cx="' + (r.x + 16 + i * 11) + '" cy="' + (r.y + r.h - 16) + '" r="3.4"><title>' + esc(e.name) + '</title></circle>';
      });
      if (enemies.length > 4) {
        tokens += '<text class="room-sub" x="' + (r.x + 59) + '" y="' + (r.y + r.h - 12) + '">+' + (enemies.length - 4) + '</text>';
      }
      var loot = Object.keys(loc.loot || {}).filter(function (k) { return loc.loot[k] > 0; });
      if (loot.length) { tokens += chestIcon(r.x + r.w - 20, r.y + r.h - 22); }
      if (loc.locked_by) { tokens += lockIcon(r.x + 8, r.y + 8); }
      if (id === currentId) { tokens += heroStar(r.x + r.w - 20, r.y + 20); }
      return '<g class="' + cls + '" data-room="' + esc(id) + '"><title>' + esc(loc.title) + '</title>' +
        '<rect class="room-rect" x="' + r.x + '" y="' + r.y + '" width="' + r.w + '" height="' + r.h + '" rx="10"/>' +
        label + '<text class="room-sub" x="' + r.cx + '" y="' + (r.y + r.h - 28) + '">' + esc(loc.kind || 'room') + '</text>' +
        tokens + '</g>';
    }).join('');
    var vb = [0, 0, VIEW_W, VIEW_H];
    if (options.preview && rects[currentId]) {
      var keep = {};
      keep[currentId] = true;
      (world.locations[currentId].exits || []).forEach(function (id) { if (rects[id]) { keep[id] = true; } });
      ids.forEach(function (id) {
        if (((world.locations[id].exits || []).indexOf(currentId)) >= 0) { keep[id] = true; }
      });
      var minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
      Object.keys(keep).forEach(function (id) {
        var r = rects[id];
        minX = Math.min(minX, r.x); minY = Math.min(minY, r.y);
        maxX = Math.max(maxX, r.x + r.w); maxY = Math.max(maxY, r.y + r.h);
      });
      var pad = 46;
      minX = Math.max(0, minX - pad); minY = Math.max(0, minY - pad);
      maxX = Math.min(VIEW_W, maxX + pad); maxY = Math.min(VIEW_H, maxY + pad);
      vb = [minX, minY, maxX - minX, maxY - minY];
    }
    return '<svg class="map-svg' + (options.preview ? ' preview' : '') + '" viewBox="' + vb.join(' ') + '" preserveAspectRatio="xMidYMid meet" role="img" aria-label="' + esc(world.title || 'Карта') + '">' +
      '<defs>' +
        '<pattern id="map-grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="var(--line)" stroke-width=".5"/></pattern>' +
        '<pattern id="map-hatch" width="9" height="9" patternTransform="rotate(45)" patternUnits="userSpaceOnUse"><line x1="0" y1="0" x2="0" y2="9" stroke="var(--line-strong)" stroke-width=".8" opacity=".5"/></pattern>' +
      '</defs>' +
      '<rect x="' + vb[0] + '" y="' + vb[1] + '" width="' + vb[2] + '" height="' + vb[3] + '" fill="url(#map-grid)"/>' +
      '<g class="map-viewport">' + corridors + doors + rooms + '</g>' +
      '<g transform="translate(' + (vb[0] + vb[2] - 42) + ' ' + (vb[1] + 42) + ')"><circle r="20" fill="none" stroke="var(--line-strong)" stroke-width="1"/><path d="M0 -15l2.7 11.5L15 0 2.7 2.7 0 15l-2.7-12.3L-15 0l12.3-2.7z" fill="var(--muted)"/><text class="map-compass" y="34">N</text></g>' +
    '</svg>';
  }

  function roomInfo(world, state, id) {
    var loc = world.locations[id];
    if (!loc) { return '<span class="eyebrow">Комната</span><p class="muted">Нет данных.</p>'; }
    var visited = (state.visited || []).indexOf(id) >= 0;
    var here = state.location && state.location.id === id;
    var enemies = (loc.enemies || []).filter(function (e) { return e.hp > 0; });
    var loot = Object.keys(loc.loot || {}).filter(function (k) { return loc.loot[k] > 0; });
    var exits = (loc.exits || []).map(function (to) {
      var target = world.locations[to] || {};
      return '<span class="exit' + (target.locked_by ? ' locked' : '') + '">' + esc(target.title || to) + '</span>';
    }).join('');
    return '<span class="eyebrow">' + (here ? 'вы здесь' : visited ? 'посещено' : 'не исследовано') + '</span>' +
      '<h3>' + esc(loc.title) + '</h3><p>' + esc(loc.description) + '</p>' +
      (loc.ambient ? '<p class="muted">' + esc(loc.ambient) + '</p>' : '') +
      (exits ? '<div class="side-label">Выходы</div><div class="exits">' + exits + '</div>' : '') +
      (enemies.length ? '<div class="side-label">Враги</div>' + enemies.map(function (e) {
        return '<div class="enemy"><div class="enemy-top"><b>' + esc(e.name) + '</b><span>' + e.hp + '/' + e.hp_max + '</span></div><div class="enemy-hp"><i style="width:' + Math.round(100 * e.hp / e.hp_max) + '%"></i></div></div>';
      }).join('') : '') +
      (loot.length ? '<div class="side-label">Добыча</div><div class="loot">' + loot.map(function (name) {
        return '<span class="chip">' + esc(name) + ' ×' + loc.loot[name] + '</span>';
      }).join('') + '</div>' : '') +
      (loc.locked_by ? '<p class="micro" style="margin-top:10px">Заперто: нужен «' + esc(loc.locked_by) + '».</p>' : '') +
      '<button type="button" class="button button-outline button-full" style="margin-top:12px" data-map-focus="' + esc(id) + '">Приблизить</button>';
  }

  function Controller(canvas, world, state) {
    this.canvas = canvas; this.world = world; this.state = state;
    this.svg = canvas.querySelector('svg');
    this.g = canvas.querySelector('.map-viewport');
    this.scale = 1; this.tx = 0; this.ty = 0;
    this.pointers = new Map(); this.last = null; this.pinch = null;
    this.abort = new AbortController();
    this.bind(); this.apply();
  }
  Controller.prototype.toSvg = function (clientX, clientY) {
    var pt = this.svg.createSVGPoint();
    pt.x = clientX; pt.y = clientY;
    var ctm = this.svg.getScreenCTM();
    return ctm ? pt.matrixTransform(ctm.inverse()) : {x: 0, y: 0};
  };
  Controller.prototype.apply = function () {
    if (!this.g) { return; }
    this.g.setAttribute('transform', 'translate(' + this.tx + ' ' + this.ty + ') scale(' + this.scale + ')');
    var label = document.getElementById('map-scale');
    if (label) { label.textContent = Math.round(this.scale * 100) + '%'; }
  };
  Controller.prototype.zoom = function (factor, clientX, clientY) {
    var p = this.toSvg(clientX, clientY);
    var next = clamp(this.scale * factor, 0.65, 6);
    this.tx = p.x - (p.x - this.tx) * (next / this.scale);
    this.ty = p.y - (p.y - this.ty) * (next / this.scale);
    this.scale = next; this.apply();
  };
  Controller.prototype.centerZoom = function (factor) {
    var r = this.canvas.getBoundingClientRect();
    this.zoom(factor, r.left + r.width / 2, r.top + r.height / 2);
  };
  Controller.prototype.fit = function () { this.scale = 1; this.tx = 0; this.ty = 0; this.apply(); };
  Controller.prototype.focus = function (id) {
    var r = roomRects(this.world)[id];
    if (!r) { return; }
    this.scale = clamp(Math.max(1.5, 430 / Math.max(r.w, r.h)), 1.5, 3);
    this.tx = VIEW_W / 2 - r.cx * this.scale;
    this.ty = VIEW_H / 2 - r.cy * this.scale;
    this.apply();
  };
  Controller.prototype.bind = function () {
    var self = this, signal = this.abort.signal;
    this.canvas.addEventListener('wheel', function (e) {
      e.preventDefault();
      self.zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX, e.clientY);
    }, {passive: false, signal: signal});
    this.canvas.addEventListener('pointerdown', function (e) {
      try { self.canvas.setPointerCapture(e.pointerId); } catch (err) { /* */ }
      self.pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
      if (self.pointers.size === 1) {
        self.canvas.classList.add('dragging');
        self.last = {x: e.clientX, y: e.clientY};
      }
    }, {signal: signal});
    this.canvas.addEventListener('pointermove', function (e) {
      if (!self.pointers.has(e.pointerId)) { return; }
      self.pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
      if (self.pointers.size === 2) {
        var pts = Array.from(self.pointers.values());
        var dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        if (self.pinch) { self.zoom(dist / self.pinch, (pts[0].x + pts[1].x) / 2, (pts[0].y + pts[1].y) / 2); }
        self.pinch = dist;
        return;
      }
      if (!self.last) { return; }
      var ctm = self.svg.getScreenCTM();
      var k = ctm ? ctm.a : 1;
      self.tx += (e.clientX - self.last.x) / k;
      self.ty += (e.clientY - self.last.y) / k;
      self.last = {x: e.clientX, y: e.clientY};
      self.apply();
    }, {signal: signal});
    function end(e) {
      self.pointers.delete(e.pointerId);
      if (self.pointers.size === 0) { self.canvas.classList.remove('dragging'); self.last = null; self.pinch = null; }
    }
    this.canvas.addEventListener('pointerup', end, {signal: signal});
    this.canvas.addEventListener('pointercancel', end, {signal: signal});
  };
  Controller.prototype.destroy = function () { this.abort.abort(); };

  function ensureControls() {
    var overlay = document.getElementById('map-overlay');
    if (!overlay || overlay.dataset.bound) { return; }
    overlay.dataset.bound = '1';
    overlay.addEventListener('click', function (e) {
      var action = e.target.closest('[data-map-action]');
      if (action) {
        var act = action.getAttribute('data-map-action');
        if (act === 'close') { close(); }
        else if (current.controller) {
          if (act === 'in') { current.controller.centerZoom(1.25); }
          else if (act === 'out') { current.controller.centerZoom(1 / 1.25); }
          else if (act === 'fit') { current.controller.fit(); }
          else if (act === 'focus') { current.controller.focus(current.state.location.id); }
        }
        return;
      }
      var focus = e.target.closest('[data-map-focus]');
      if (focus && current.controller) { current.controller.focus(focus.getAttribute('data-map-focus')); return; }
      var room = e.target.closest('[data-room]');
      if (room && current.world) {
        document.getElementById('map-room').innerHTML = roomInfo(current.world, current.state, room.getAttribute('data-room'));
      }
    });
    document.addEventListener('keydown', function (e) {
      var overlay = document.getElementById('map-overlay');
      if (!overlay || overlay.hidden) { return; }
      if (e.key === 'Escape') { close(); }
      else if ((e.key === '+' || e.key === '=') && current.controller) { current.controller.centerZoom(1.25); }
      else if (e.key === '-' && current.controller) { current.controller.centerZoom(1 / 1.25); }
      else if (e.key === '0' && current.controller) { current.controller.fit(); }
      else if (e.key === 'ArrowLeft' && current.controller) { current.controller.tx += 40; current.controller.apply(); }
      else if (e.key === 'ArrowRight' && current.controller) { current.controller.tx -= 40; current.controller.apply(); }
      else if (e.key === 'ArrowUp' && current.controller) { current.controller.ty += 40; current.controller.apply(); }
      else if (e.key === 'ArrowDown' && current.controller) { current.controller.ty -= 40; current.controller.apply(); }
    });
  }

  function open(world, state) {
    if (!world) { return; }
    ensureControls();
    current.world = world; current.state = state;
    var overlay = document.getElementById('map-overlay');
    document.getElementById('map-title').textContent = world.title || 'Карта';
    var canvas = document.getElementById('map-canvas');
    canvas.innerHTML = board(world, state, {});
    if (DC.room && DC.room.decorate) { DC.room.decorate(canvas); }
    document.getElementById('map-room').innerHTML = roomInfo(world, state, state.location.id);
    if (current.controller) { current.controller.destroy(); }
    current.controller = new Controller(canvas, world, state);
    overlay.hidden = false;
    document.body.style.overflow = 'hidden';
    var closeBtn = overlay.querySelector('[data-map-action="close"]');
    if (closeBtn) { closeBtn.focus(); }
  }
  function close() {
    var overlay = document.getElementById('map-overlay');
    if (!overlay) { return; }
    overlay.hidden = true;
    document.body.style.overflow = '';
    if (current.controller) { current.controller.destroy(); current.controller = null; }
  }
  function previewHTML(world, state) {
    if (!world) { return ''; }
    return '<div class="scene-map" data-open-map title="Открыть карту">' + board(world, state, {preview: true}) +
      '<span class="map-open-hint">Открыть атлас</span></div>';
  }

  DC.map = {open: open, close: close, previewHTML: previewHTML, roomInfo: roomInfo, svg: function (w, s) { return board(w, s, {}); }};
})();