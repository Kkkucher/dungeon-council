/* Dungeon Council — панели обоснования, сцены и журнала. */
(function () {
  'use strict';
  var DC = window.DC = window.DC || {};
  var VERDICT_RU = {allowed: 'разрешено', partial: 'частично', denied: 'отказ', error: 'ошибка'};
  var MODE_RU = {multi: 'Арбитр + Рассказчик', single: 'Один агент'};

  function esc(value) { return DC.esc(value); }
  function plural(n, one, few, many) { return DC.plural(n, one, few, many); }

  function why(turn) {
    var box = document.getElementById('tab-why');
    if (!box) { return; }
    if (!turn) {
      box.innerHTML = '<div class="empty-why">Кликните по ответу мастера или отправьте первый ход — здесь появятся вердикт, факты, цитаты правил и вызовы MCP.</div>';
      return;
    }
    var verdict = turn.error ? 'error' : turn.verdict;
    var badge = turn.mode === 'single' && !turn.error
      ? '<span class="verdict single">один агент</span>'
      : '<span class="verdict ' + esc(verdict || 'allowed') + '">' + esc(VERDICT_RU[verdict] || verdict || '') + '</span>';
    var html = '<div class="why-head">' + badge + '<span class="turn-mode">' + esc(MODE_RU[turn.mode] || '') + '</span>' +
      '<span class="turn-trace">' + esc(turn.trace_id || '') + '</span></div>';
    if (turn.rationale) { html += '<p class="rationale">' + esc(turn.rationale) + '</p>'; }
    if (turn.facts && turn.facts.length) {
      html += '<div class="side-label">Факты</div><ul class="fact-list">' + turn.facts.map(function (f) {
        return '<li>' + esc(f) + '</li>';
      }).join('') + '</ul>';
    }
    html += '<div class="side-label">Правила SRD 5.1</div>';
    if (turn.rules && turn.rules.length) {
      html += turn.rules.map(function (r) {
        return '<details class="rule-card"><summary><code>' + esc(r.id) + '</code><b>' + esc(r.title) + '</b></summary><p>' + esc(r.text) + '</p></details>';
      }).join('');
    } else {
      html += '<p class="empty-line">Механика не потребовалась.</p>';
    }
    html += '<div class="side-label">Вызовы MCP</div>';
    if (turn.tool_calls && turn.tool_calls.length) {
      html += turn.tool_calls.map(function (call) {
        var res = call.result;
        var isList = Array.isArray(res);
        if (!res || typeof res !== 'object') { res = {}; }
        var ok = isList ? true : res.ok !== false;
        var message = isList ? ('результат: ' + res.length + ' элементов') : (res.message || '');
        return '<div class="tool-call ' + (ok ? '' : 'bad') + '">' +
          '<div class="tool-head"><code>' + esc(call.tool) + '</code>' +
            (call.auto ? '<span class="badge-auto">авто</span>' : '') +
            '<span class="' + (ok ? 'badge-ok' : 'badge-fail') + '">' + (ok ? 'ok' : 'отказ') + '</span></div>' +
          '<div class="tool-args">' + esc(JSON.stringify(call.args || {})) + '</div>' +
          '<div class="tool-msg">' + esc(message) + '</div></div>';
      }).join('');
    } else {
      html += '<p class="empty-line">Инструменты не вызывались — свободное действие.</p>';
    }
    if (turn.llm_calls && turn.llm_calls.length) {
      html += '<div class="side-label">Модель</div>' + turn.llm_calls.map(function (m) {
        return '<div class="llm-line"><span>' + esc(m.model || '') + '</span><span>' + (m.latency_s || '') + ' c</span>' +
          '<span>' + (m.prompt_tokens != null ? m.prompt_tokens + '→' : '') + (m.completion_tokens != null ? m.completion_tokens : '') + '</span></div>';
      }).join('');
    }
    var tools = (turn.tool_calls || []).length;
    var rules = (turn.rules || []).length;
    html += '<div class="side-label">Итог</div><div class="llm-line"><span>' + (turn.latency_s != null ? turn.latency_s + ' c' : '') +
      '</span><span>' + tools + ' ' + plural(tools, 'вызов', 'вызова', 'вызовов') + '</span><span>' + rules + ' ' +
      plural(rules, 'правило', 'правила', 'правил') + '</span></div>';
    box.innerHTML = html;
  }

  function scene() {
    var box = document.getElementById('tab-scene');
    if (!box || !DC.state.campaign) { return; }
    var campaign = DC.state.campaign;
    var st = campaign.state;
    var world = campaign.world;
    var loc = world.locations[st.location.id] || st.location;
    var enemies = (loc.enemies || []).map(function (e) {
      return '<div class="enemy' + (e.hp <= 0 ? ' dead' : '') + '"><div class="enemy-top"><b>' + esc(e.name) + '</b>' +
        '<span>' + esc(e.id) + ' · КД ' + e.ac + ' · ' + e.hp + '/' + e.hp_max + '</span></div>' +
        (e.hp > 0 ? '<div class="enemy-hp"><i style="width:' + Math.round(100 * e.hp / e.hp_max) + '%"></i></div>' : '') + '</div>';
    }).join('');
    var loot = Object.keys(loc.loot || {}).map(function (name) {
      return '<span class="chip">' + esc(name) + ' ×' + loc.loot[name] + '</span>';
    }).join('');
    var exits = (loc.exits || []).map(function (id) {
      var target = world.locations[id] || {};
      return '<span class="exit' + (target.locked_by ? ' locked' : '') + '">' + esc(target.title || id) + (target.locked_by ? ' · заперто' : '') + '</span>';
    }).join('');
    box.innerHTML =
      '<div class="scene-map-head" style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">' +
        '<span class="eyebrow">2D-карта</span><button type="button" class="link-button" data-open-map>Открыть атлас</button></div>' +
      DC.map.previewHTML(world, st) +
      '<div class="loc-head"><h3>' + esc(loc.title) + '</h3><span class="micro">' + esc(loc.kind || '') + '</span></div>' +
      '<p class="loc-desc">' + esc(loc.description) + '</p>' +
      (loc.ambient ? '<p class="loc-ambient">' + esc(loc.ambient) + '</p>' : '') +
      (exits ? '<div class="side-label">Выходы</div><div class="exits">' + exits + '</div>' : '') +
      '<div class="side-label">Враги рядом</div>' + (enemies || '<p class="empty-line">Никого.</p>') +
      (loot ? '<div class="side-label">Добыча</div><div class="loot">' + loot + '</div>' : '') +
      '<div class="goal-note"><b>Цель:</b> ' + esc((campaign.scenario && campaign.scenario.goal) || st.character.goal || '') + '</div>';
    if (DC.room) { DC.room.render(); DC.room.decorate(box.querySelector('.scene-map')); }
  }

  function journal() {
    var box = document.getElementById('tab-journal');
    if (!box) { return; }
    var events = DC.state.journal || [];
    var rows = events.slice(-200).map(function (ev) {
      var p = ev.payload || {};
      var time = new Date((ev.ts || 0) * 1000).toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
      if (ev.kind === 'turn') {
        return '<details class="journal-row"><summary><span class="j-time">' + time + '</span><span class="j-name">ход</span>' +
          '<span class="j-msg">' + esc(p.action || '') + ' · ' + esc(p.verdict || '') + '</span></summary>' +
          '<pre>' + esc(JSON.stringify({mode: p.mode, verdict: p.verdict, rationale: p.rationale,
            tools: (p.tool_calls || []).map(function (c) { return c.tool; })}, null, 2)) + '</pre></details>';
      }
      var res = p.result || {};
      var ok = res.ok !== false;
      return '<details class="journal-row"><summary><span class="j-time">' + time + '</span>' +
        '<span class="j-name">' + esc(p.tool || 'tool') + (ok ? '' : ' ✕') + '</span>' +
        '<span class="j-msg">' + esc(res.message || '') + '</span></summary>' +
        '<pre>' + esc(JSON.stringify({args: p.args || {}, result: res}, null, 2)) + '</pre></details>';
    }).join('');
    box.innerHTML = '<div class="journal-head"><span class="micro">MCP и ходы · ' + events.length + '</span>' +
      '<button type="button" class="link-button" data-journal-refresh>обновить</button></div>' +
      (rows || '<p class="empty-line">Журнал пуст.</p>');
  }

  function memory() {
    var box = document.getElementById('tab-memory');
    if (!box || !DC.state.campaign) { return; }
    box.innerHTML = '<p class="empty-line">Загружаю…</p>';
    fetch('/api/campaigns/' + encodeURIComponent(DC.state.campaign.id) + '/memory')
      .then(function (r) { return r.json(); })
      .then(function (d) { renderMemoryList(box, d.facts || []); })
      .catch(function () { box.innerHTML = '<p class="empty-line">Память недоступна.</p>'; });
  }

  function renderMemoryList(box, facts) {
    var head = '<div class="memory-head"><span class="micro">Летопись · ' + facts.length + ' ' +
      plural(facts.length, 'факт', 'факта', 'фактов') + '</span></div>';
    if (!facts.length) {
      box.innerHTML = head + '<p class="empty-line">Летопись пуста. Факты появятся после нескольких подтверждённых ходов.</p>';
      return;
    }
    box.innerHTML = head + facts.map(function (f, i) {
      return '<div class="memory-fact"><div class="memory-text">' + esc(f) + '</div>' +
        '<div class="memory-actions">' +
        '<button type="button" class="link-button" data-mem-edit="' + i + '">изменить</button>' +
        '<button type="button" class="link-button danger" data-mem-del="' + i + '">удалить</button></div></div>';
    }).join('');
  }

  DC.panels = {why: why, scene: scene, journal: journal, memory: memory};
})();