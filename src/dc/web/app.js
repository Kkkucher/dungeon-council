/* Dungeon Council — приложение: старт, стол, история, SSE, лист персонажа. */
(function () {
  'use strict';
  var DC = window.DC = window.DC || {};

  var S = {
    catalog: null, health: null, campaigns: [], hero: null, scenario: null,
    campaign: null, turns: [], selectedTurn: null, journal: [],
    mode: 'multi', tab: 'chat', busy: false, lastError: null, layout: null
  };
  DC.state = S;

  var widgetCollapsed = {};

  var CLASS_RU = {fighter: 'Воин', wizard: 'Волшебница', rogue: 'Плут', cleric: 'Жрец'};
  var ABILITY_RU = {str: 'СИЛ', dex: 'ЛОВ', con: 'ТЕЛ', int: 'ИНТ', wis: 'МДР', cha: 'ХАР'};
  var FEATURE_RU = {second_wind: 'Второе дыхание', action_surge: 'Всплеск действий', channel_divinity: 'Изгнание нежити', cunning_action: 'Хитрое действие'};
  var PASSIVE_RU = {sneak_attack: 'Скрытая атака', cunning_action: 'Хитрое действие'};
  var CONDITION_RU = {unconscious: 'без сознания', asleep: 'спит', frightened: 'в страхе', hidden: 'скрыт'};
  var VERDICT_RU = {allowed: 'разрешено', partial: 'частично', denied: 'отказ', error: 'ошибка'};
  var MODE_RU = {multi: 'Арбитр + Рассказчик', single: 'Один агент'};
  var DIFF_CLASS = {'легко': 'easy', 'средне': 'medium', 'тяжело': 'hard', 'смертельно': 'deadly'};
  var ENT = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};

  var TITLES = {hero: 'Персонаж', hp: 'Хиты', abilities: 'Характеристики', turn: 'Ход', resources: 'Ресурсы',
    spells: 'Заклинания', inventory: 'Инвентарь', location: 'Локация', enemies: 'Враги', map: 'Карта',
    quick_actions: 'Быстрые заявки', why: 'Обоснование'};
  var FONTS = {serif: 'var(--serif)', sans: 'var(--sans)', mono: 'var(--mono)'};
  var WIDTHS = {narrow: '600px', normal: '760px', wide: '940px'};
  var PALETTES = {
    tavern: {bg: '#14110f', bg2: '#100d0c', surface: '#1d1916', surface2: '#26211d', ink: '#ece3d6', ink2: '#c9bdaa',
      muted: '#a39584', faint: '#7a6e5f', line: '#3a322b', lineStrong: '#4a4139', accent: '#d9a441', accent2: '#c08a2c',
      danger: '#d1603d', success: '#7fb069', gold: '#d9a441', onAccent: '#1a1408',
      mapBg: '#15110e', room: '#1d1916', roomVisited: '#26312a', roomCurrent: '#3a2f1d', corridor: '#3a322b',
      dot: 'rgba(236,227,214,.05)', shadow: '0 18px 40px rgba(0,0,0,.45)'},
    parchment: {bg: '#efe6d2', bg2: '#e6dbc3', surface: '#f7f0e1', surface2: '#e6dbc3', ink: '#2b2116', ink2: '#4a3c2a',
      muted: '#6e5d47', faint: '#9c8a6d', line: '#cdbd9c', lineStrong: '#b3a079', accent: '#8a4b16', accent2: '#6f3c0f',
      danger: '#a83a22', success: '#4f7a3a', gold: '#a06a10', onAccent: '#fbf5e8',
      mapBg: '#e7dcc3', room: '#f6eedc', roomVisited: '#dde4c9', roomCurrent: '#f2d9c2', corridor: '#c9bca7',
      dot: 'rgba(43,33,22,.06)', shadow: '0 18px 40px rgba(50,38,20,.12)'},
    night: {bg: '#0f1420', bg2: '#0b0f18', surface: '#161c2b', surface2: '#1e2638', ink: '#dde4f0', ink2: '#b6c2d8',
      muted: '#8a97b0', faint: '#64718c', line: '#2c3650', lineStrong: '#3d4a6a', accent: '#7fa7e0', accent2: '#5f88c4',
      danger: '#d46a6a', success: '#6fb59a', gold: '#d9b36a', onAccent: '#0c1220',
      mapBg: '#0d121c', room: '#161c2b', roomVisited: '#1e2a35', roomCurrent: '#24324a', corridor: '#2c3650',
      dot: 'rgba(221,228,240,.045)', shadow: '0 18px 40px rgba(0,0,0,.5)'},
    crypt: {bg: '#0c0a0a', bg2: '#080707', surface: '#151112', surface2: '#1d1718', ink: '#e6dcdc', ink2: '#c4b2b2',
      muted: '#8f8183', faint: '#6a5e60', line: '#33282a', lineStrong: '#463638', accent: '#c0392b', accent2: '#9e2f23',
      danger: '#e0533f', success: '#7fa06a', gold: '#d08a3a', onAccent: '#fff4f2',
      mapBg: '#0d0b0b', room: '#151112', roomVisited: '#22201c', roomCurrent: '#2e1c1c', corridor: '#33282a',
      dot: 'rgba(230,220,220,.045)', shadow: '0 18px 40px rgba(0,0,0,.55)'},
    forest: {bg: '#101611', bg2: '#0c120d', surface: '#172019', surface2: '#1f2a21', ink: '#e3eadb', ink2: '#c2cdb6',
      muted: '#93a38c', faint: '#6b7a64', line: '#2f3e31', lineStrong: '#41543f', accent: '#a3c46a', accent2: '#83a04f',
      danger: '#d1603d', success: '#7fb069', gold: '#d9a441', onAccent: '#141c0e',
      mapBg: '#0e130f', room: '#172019', roomVisited: '#1f2c22', roomCurrent: '#2c3a24', corridor: '#2f3e31',
      dot: 'rgba(227,234,219,.045)', shadow: '0 18px 40px rgba(0,0,0,.5)'}
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) { return ENT[c]; });
  }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function mod(score) { return Math.floor((Number(score) - 10) / 2); }
  function fmtMod(n) { return (n >= 0 ? '+' : '') + n; }
  function plural(n, one, few, many) {
    var abs = Math.abs(n) % 100, last = abs % 10;
    if (abs > 10 && abs < 20) { return many; }
    if (last === 1) { return one; }
    if (last >= 2 && last <= 4) { return few; }
    return many;
  }
  function classRu(id) { return CLASS_RU[id] || id; }
  function heroName(id) {
    if (!S.catalog) { return id; }
    for (var i = 0; i < S.catalog.heroes.length; i++) {
      if (S.catalog.heroes[i].id === id) { return S.catalog.heroes[i].name; }
    }
    return id;
  }
  function relTime(ts) {
    var diff = Math.max(1, Math.floor(Date.now() / 1000 - Number(ts || 0)));
    if (diff < 60) { return 'только что'; }
    if (diff < 3600) { return Math.floor(diff / 60) + ' мин'; }
    if (diff < 86400) { return Math.floor(diff / 3600) + ' ч'; }
    return Math.floor(diff / 86400) + ' дн';
  }
  function scrollBottom() {
    var feed = $('#feed');
    if (!feed) { return; }
    if (window.innerWidth <= 980) { window.scrollTo(0, document.body.scrollHeight); }
    else { feed.scrollTop = feed.scrollHeight; }
  }

  var ICONS = {
    map: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 6.5L9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20z"/><path d="M9 4v13.5M15 6.5V20"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M4 12h15M13 6l6 6-6 6"/></svg>',
    sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="12" cy="12" r="4.2"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M19.1 4.9l-1.8 1.8M6.7 17.3l-1.8 1.8"/></svg>',
    moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/></svg>'
  };
  function icon(name) { return ICONS[name] || ''; }
  function applyIcons(root) {
    $$('[data-icon]', root || document).forEach(function (el) { el.innerHTML = icon(el.getAttribute('data-icon')); });
  }

  function sigil(kind) {
    var paths = {
      sword: '<path d="M32 7l5 8v19l-5 7-5-7V15z" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linejoin="round"/><path d="M22 36h20M32 43v14" fill="none" stroke="currentColor" stroke-width="2.3"/>',
      spellbook: '<path d="M13 16c6-3 13-3 19 1 6-4 13-4 19-1v33c-6-3-13-3-19 1-6-4-13-4-19-1z" fill="none" stroke="currentColor" stroke-width="2" /><path d="M32 17v33" stroke="currentColor" stroke-width="1.3" opacity=".5"/><path d="M38 25l2 5 5 2-5 2-2 5-2-5-5-2 5-2z" fill="currentColor"/>',
      dagger: '<path d="M32 8l4 7v16l-4 5-4-5V15z" fill="none" stroke="currentColor" stroke-width="2.3"/><path d="M25 38h14M32 38v15" stroke="currentColor" stroke-width="2.3"/>',
      sun: '<circle cx="32" cy="32" r="10" fill="none" stroke="currentColor" stroke-width="2"/><path d="M32 8v7M32 49v7M8 32h7M49 32h7M15 15l5 5M44 44l5 5M49 15l-5 5M20 44l-5 5" stroke="currentColor" stroke-width="2"/>'
    };
    return '<svg viewBox="0 0 64 64" aria-hidden="true">' + (paths[kind] || paths.sword) + '</svg>';
  }
  function sigilForClass(cls) {
    return cls === 'wizard' ? 'spellbook' : cls === 'rogue' ? 'dagger' : cls === 'cleric' ? 'sun' : 'sword';
  }

  async function api(path, opts) {
    opts = opts || {};
    var headers = Object.assign({'Content-Type': 'application/json'}, opts.headers || {});
    var resp = await fetch(path, Object.assign({}, opts, {headers: headers}));
    if (!resp.ok) {
      var msg = resp.status + ' ' + resp.statusText;
      try { var body = await resp.json(); if (body && body.detail) { msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail); } } catch (e) { /* */ }
      throw new Error(msg);
    }
    return resp.json();
  }
  function toast(message, kind) {
    var box = $('#toasts');
    if (!box) { return; }
    var el = document.createElement('div');
    el.className = 'toast' + (kind === 'bad' ? ' bad' : '');
    el.textContent = message;
    box.appendChild(el);
    setTimeout(function () { el.remove(); }, 6000);
  }
  DC.esc = esc; DC.api = api; DC.toast = toast; DC.plural = plural;
  DC.classRu = classRu; DC.heroName = heroName; DC.icon = icon; DC.openMap = openMap;

  /* ---------- тема ---------- */
  function setTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('dc.theme', theme);
    $$('#theme-toggle-start, #theme-toggle-game').forEach(function (b) {
      b.innerHTML = icon(theme === 'night' ? 'sun' : 'moon');
      b.title = theme === 'night' ? 'Светлая тема' : 'Ночная тема';
    });
  }

  /* ---------- оформление (агент-Оформитель) ---------- */
  var DESIGN_VARS = ['--bg', '--bg-2', '--surface', '--surface-2', '--ink', '--ink-2', '--muted', '--faint',
    '--line', '--line-strong', '--accent', '--accent-2', '--danger', '--success', '--gold', '--on-accent',
    '--map-bg', '--room', '--room-visited', '--room-current', '--corridor', '--dot', '--shadow',
    '--story-font', '--scale', '--story-w'];

  function applyTheme(t) {
    if (!t) { return; }
    var root = document.documentElement.style;
    var pal = PALETTES[t.palette] || PALETTES.tavern;
    var map = {
      '--bg': pal.bg, '--bg-2': pal.bg2, '--surface': pal.surface, '--surface-2': pal.surface2,
      '--ink': pal.ink, '--ink-2': pal.ink2, '--muted': pal.muted, '--faint': pal.faint,
      '--line': pal.line, '--line-strong': pal.lineStrong, '--accent': pal.accent, '--accent-2': pal.accent2,
      '--danger': pal.danger, '--success': pal.success, '--gold': pal.gold, '--on-accent': pal.onAccent,
      '--map-bg': pal.mapBg, '--room': pal.room, '--room-visited': pal.roomVisited,
      '--room-current': pal.roomCurrent, '--corridor': pal.corridor, '--dot': pal.dot, '--shadow': pal.shadow
    };
    for (var k in map) { root.setProperty(k, map[k]); }
    if (/^#[0-9a-f]{6}$/i.test(t.accent || '')) { root.setProperty('--accent', t.accent); }
    root.setProperty('--story-font', FONTS[t.font] || FONTS.serif);
    root.setProperty('--scale', Math.min(1.3, Math.max(0.85, Number(t.font_scale) || 1)));
    root.setProperty('--story-w', WIDTHS[t.story_width] || WIDTHS.normal);
  }

  function clearDesignTheme() {
    var root = document.documentElement.style;
    DESIGN_VARS.forEach(function (k) { root.removeProperty(k); });
  }

  function setLayout(l, customized) {
    S.layout = l;
    widgetCollapsed = {};
    if (customized && l && l.theme) { applyTheme(l.theme); }
    else { clearDesignTheme(); }
    renderQuick();
  }

  /* ---------- статус ---------- */
  function setStatus(el, label, cls, detail) {
    if (!el) { return; }
    el.className = 'status ' + (cls || '');
    el.innerHTML = '<i></i><span></span>';
    el.querySelector('span').textContent = label;
    el.title = detail || label;
  }
  async function refreshHealth() {
    try { S.health = await api('/api/health'); }
    catch (e) { S.health = {ok: false, gm: {provider: 'unknown', detail: e.message}}; }
    renderStatus();
  }
  function renderStatus() {
    var h = S.health || {}, gm = h.gm || {};
    var label = 'нет модели', cls = 'bad', detail = gm.detail || '';
    if (gm.provider === 'demo') { label = 'демо · правила'; cls = 'ok'; }
    else if (gm.provider === 'cloud') { label = 'облако · ' + (gm.model || 'модель'); cls = gm.configured === false ? 'bad' : 'ok'; }
    else if (gm.provider === 'ollama') { label = 'Ollama · ' + (gm.model || ''); cls = h.ok ? 'ok' : 'bad'; }
    setStatus($('#start-status'), label, cls, detail);
    setStatus($('#game-status'), label, cls, detail);
    var note = $('#gen-note');
    if (note && h.worldgen) {
      if (h.worldgen.available) {
        note.textContent = h.worldgen.kind === 'cloud' ? 'Генератор: облако.' : 'Генератор: шаблон без облака.';
      } else { note.textContent = 'Генератор не настроен.'; }
      var btn = $('#generate-btn');
      if (btn) { btn.disabled = !h.worldgen.available; }
    }
  }

  /* ---------- старт ---------- */
  function heroCard(h) {
    var selected = h.id === S.hero;
    var stats = [
      h.hp.current + ' HP', 'КД ' + h.ac, 'ур. ' + h.level
    ].map(function (s) { return '<span class="stat-chip">' + esc(s) + '</span>'; }).join('');
    var tags = (h.difficulties || []).slice(0, 2).map(function (t) { return '<span class="stat-chip">' + esc(t) + '</span>'; }).join('');
    return '<button type="button" class="hero-card' + (selected ? ' selected' : '') + '" data-hero="' + esc(h.id) + '" role="option" aria-selected="' + selected + '">' +
      '<span class="hero-sigil">' + sigil(h.portrait || sigilForClass(h.class)) + '</span>' +
      '<span class="hero-body"><span class="hero-name">' + esc(h.name) + '</span>' +
        '<span class="hero-role">' + esc(classRu(h.class)) + ' · ' + h.level + ' уровень</span>' +
        '<span class="hero-desc">' + esc(h.background) + '</span>' +
        '<span class="hero-stats">' + stats + tags + '</span></span>' +
      '<span class="hero-check">✓</span></button>';
  }
  function scenarioRow(s, index) {
    var selected = s.id === S.scenario;
    var diff = S.hero && s.difficulty ? s.difficulty[S.hero] : null;
    var diffHtml = diff
      ? '<span class="difficulty ' + (DIFF_CLASS[diff] || 'none') + '">' + esc(diff) + '</span>'
      : '<span class="difficulty none">выберите героя</span>';
    var rec = (s.recommended || []).map(heroName).join(', ');
    return '<button type="button" class="scenario-row' + (selected ? ' selected' : '') + '" data-scenario="' + esc(s.id) + '">' +
      '<span class="scenario-index">' + String(index + 1).padStart(2, '0') + '</span>' +
      '<span><span class="scenario-title">' + esc(s.title) + '</span>' +
        '<span class="scenario-sub">' + esc(s.subtitle) + ' · ' + s.locations + ' локаций</span>' +
        '<span class="scenario-goal">' + esc(s.goal) + '</span></span>' +
      '<span class="scenario-side">' + diffHtml + '<span class="recommended">' + esc(rec) + '</span></span>' +
    '</button>';
  }
  function renderStart() {
    if (!S.catalog) { return; }
    if (!S.hero) { S.hero = S.catalog.heroes[0] ? S.catalog.heroes[0].id : null; }
    if (!S.scenario) { S.scenario = recommendedScenario(S.hero); }
    $('#hero-grid').innerHTML = S.catalog.heroes.map(heroCard).join('');
    $('#scenario-grid').innerHTML = S.catalog.scenarios.map(scenarioRow).join('');
    updateSelection();
    renderContinue();
  }
  function recommendedScenario(heroId) {
    if (!S.catalog) { return null; }
    for (var i = 0; i < S.catalog.scenarios.length; i++) {
      if ((S.catalog.scenarios[i].recommended || []).indexOf(heroId) >= 0) { return S.catalog.scenarios[i].id; }
    }
    return S.catalog.scenarios.length ? S.catalog.scenarios[0].id : null;
  }
  function updateSelection() {
    var btn = $('#start-btn'), top = $('#start-top'), summary = $('#start-summary');
    var hero = S.hero ? heroName(S.hero) : null, sc = null;
    if (S.catalog) {
      S.catalog.scenarios.forEach(function (s) { if (s.id === S.scenario) { sc = s; } });
    }
    if (!hero || !sc) {
      btn.disabled = true; btn.textContent = 'Войти в историю';
      if (top) { top.disabled = true; }
      summary.textContent = 'Сначала выберите героя';
      return;
    }
    var diff = sc.difficulty && sc.difficulty[S.hero] ? ' · ' + sc.difficulty[S.hero] : '';
    btn.disabled = false;
    btn.textContent = 'Начать за ' + hero.split(' ')[0];
    if (top) { top.disabled = false; }
    summary.textContent = hero + ' · ' + sc.title + diff;
  }
  function renderContinue() {
    var box = $('#continue-list'), count = $('#campaign-count');
    var list = S.campaigns || [];
    count.textContent = list.length ? list.length + ' ' + plural(list.length, 'запись', 'записи', 'записей') : '';
    if (!list.length) {
      box.innerHTML = '<div class="continue-empty">Сохранённых кампаний пока нет. Выберите героя и историю слева.</div>';
      return;
    }
    box.innerHTML = list.slice(0, 5).map(function (c) {
      var cls = c.hero && c.hero.class;
      return '<button type="button" class="campaign-row" data-campaign="' + esc(c.id) + '">' +
        '<span class="mini">' + sigil(sigilForClass(cls)) + '</span>' +
        '<span class="info"><span class="name">' + esc(c.name) + '</span>' +
          '<span class="meta">' + esc((c.hero && c.hero.name) || 'герой') + ' · ' + esc((c.location && c.location.title) || '') + ' · ход ' + c.turn + '</span></span>' +
        '<span class="time">' + esc(relTime(c.updated_at)) + '</span></button>';
    }).join('');
  }
  async function loadCampaigns() {
    try { S.campaigns = await api('/api/campaigns'); } catch (e) { S.campaigns = []; }
    renderContinue();
  }
  function selectHero(id) {
    S.hero = id;
    localStorage.setItem('dc.hero', id);
    var current = null;
    if (S.catalog) { S.catalog.scenarios.forEach(function (s) { if (s.id === S.scenario) { current = s; } }); }
    if (!current || !current.recommended || current.recommended.indexOf(id) < 0) { S.scenario = recommendedScenario(id); }
    renderStart();
  }
  function selectScenario(id) {
    S.scenario = id;
    localStorage.setItem('dc.scenario', id);
    if (S.catalog) { $('#scenario-grid').innerHTML = S.catalog.scenarios.map(scenarioRow).join(''); }
    updateSelection();
  }
  async function startCampaign() {
    if (S.busy || !S.hero || !S.scenario) { return; }
    S.busy = true;
    var btn = $('#start-btn'), top = $('#start-top'), old = btn.textContent;
    btn.disabled = true; btn.textContent = 'Собираю сцену…';
    if (top) { top.disabled = true; }
    try {
      var created = await api('/api/campaigns', {method: 'POST', body: JSON.stringify({hero: S.hero, scenario: S.scenario, mode: S.mode})});
      await openCampaign(created.id);
    } catch (e) { toast('Не удалось начать: ' + e.message, 'bad'); }
    finally { S.busy = false; btn.disabled = false; btn.textContent = old; if (top) { top.disabled = false; } }
  }
  async function generateWorld() {
    if (S.busy) { return; }
    if (!S.hero) { toast('Сначала выберите героя.', 'bad'); return; }
    var brief = $('#brief').value.trim();
    if (brief.length < 10) { toast('Опишите мир подробнее — минимум 10 символов.', 'bad'); return; }
    S.busy = true;
    var btn = $('#generate-btn'), old = btn.textContent;
    btn.disabled = true; btn.textContent = 'Собираю мир…';
    try {
      var created = await api('/api/campaigns', {method: 'POST', body: JSON.stringify({hero: S.hero, brief: brief, mode: S.mode})});
      await openCampaign(created.id);
    } catch (e) { toast('Генератор: ' + e.message, 'bad'); }
    finally { S.busy = false; btn.disabled = false; btn.textContent = old; }
  }

  /* ---------- переходы ---------- */
  function showScreen(name) {
    $('#start').hidden = name !== 'start';
    $('#game').hidden = name !== 'game';
    document.body.classList.remove('sheet-open', 'inspector-open');
    window.scrollTo(0, 0);
  }
  function goStart() {
    S.campaign = null; S.turns = []; S.selectedTurn = null; S.lastError = null;
    S.layout = null; widgetCollapsed = {}; clearDesignTheme();
    history.replaceState(null, '', location.pathname);
    showScreen('start');
    renderStart(); loadCampaigns(); refreshHealth();
    document.title = 'Dungeon Council — настольная история';
  }
  async function openCampaign(id) {
    try {
      var data = await api('/api/campaigns/' + encodeURIComponent(id));
      S.campaign = data; S.turns = data.turns || []; S.journal = data.journal || [];
      S.selectedTurn = S.turns.length ? S.turns[S.turns.length - 1] : null;
      S.lastError = null;
      if (!localStorage.getItem('dc.mode') && data.mode) { setMode(data.mode, true); }
      localStorage.setItem('dc.lastCampaign', id);
      history.replaceState(null, '', '#c=' + id);
      showScreen('game');
      try {
        var ui = await api('/api/campaigns/' + encodeURIComponent(id) + '/ui');
        setLayout(ui.layout, ui.customized);
      } catch (e) { setLayout(null, false); }
      renderGame();
      document.title = data.name + ' — Dungeon Council';
    } catch (e) { toast('Не удалось открыть кампанию: ' + e.message, 'bad'); goStart(); }
  }

  /* ---------- игровой экран ---------- */
  function renderGame() {
    if (!S.campaign) { return; }
    renderHeader(); renderSheet(); renderFeed(); renderWhy(S.selectedTurn);
    renderScene(); renderJournal(); renderQuick(); setTab(S.tab);
    scrollBottom();
    $('#action').focus();
  }
  function renderHeader() {
    var d = S.campaign, st = d.state;
    $('#campaign-title').textContent = d.name;
    $('#scenario-title').textContent = d.scenario ? d.scenario.title : '';
    $('#location-title').textContent = st.location.title;
    $('#turn-no').textContent = st.turn.number;
    $$('#mode-switch button').forEach(function (b) {
      var active = b.getAttribute('data-mode') === S.mode;
      b.classList.toggle('active', active);
      b.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    var note = $('#mode-note');
    if (note) { note.textContent = MODE_RU[S.mode]; }
  }
  function setMode(mode, silent) {
    S.mode = mode === 'single' ? 'single' : 'multi';
    localStorage.setItem('dc.mode', S.mode);
    $$('#mode-switch button').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-mode') === S.mode); });
    var note = $('#mode-note');
    if (note) { note.textContent = MODE_RU[S.mode]; }
    if (!silent) { toast('Следующий ход: ' + MODE_RU[S.mode] + '.'); }
  }

  function renderSheet() {
    if (!S.campaign) { return; }
    var st = S.campaign.state, c = st.character;
    var pct = Math.max(0, Math.min(100, Math.round(100 * c.hp.current / c.hp.max)));
    var hpClass = pct < 34 ? ' low' : pct < 67 ? ' mid' : '';
    var abilities = ['str', 'dex', 'con', 'int', 'wis', 'cha'].map(function (k) {
      return '<div class="ability"><small>' + ABILITY_RU[k] + '</small><b>' + c.abilities[k] + '</b><em>' + fmtMod(mod(c.abilities[k])) + '</em></div>';
    }).join('');
    var features = Object.keys(c.features || {}).map(function (k) {
      var left = c.features[k], max = (c.features_max && c.features_max[k] != null) ? c.features_max[k] : left;
      var pips = '';
      for (var i = 0; i < max; i++) { pips += '<span class="pip' + (i < left ? ' full' : '') + '"></span>'; }
      return '<div class="feature-row"><span>' + esc(FEATURE_RU[k] || k) + '</span><span class="uses">' + pips + '</span></div>';
    }).join('');
    var passives = (c.passives || []).map(function (k) { return '<span class="chip">' + esc(PASSIVE_RU[k] || k) + '</span>'; }).join('');
    var slots = Object.keys(c.spell_slots || {}).map(function (lvl) {
      var left = c.spell_slots[lvl], max = (c.spell_slots_max && c.spell_slots_max[lvl] != null) ? c.spell_slots_max[lvl] : left;
      var pips = '';
      for (var i = 0; i < max; i++) { pips += '<span class="pip' + (i < left ? ' full' : '') + '"></span>'; }
      return '<div class="slot-row"><span>Ячейки ' + lvl + ' ур.</span><span class="pips">' + pips + '</span></div>';
    }).join('');
    var spells = (c.spells_known || []).map(function (s) { return '<span class="chip">' + esc(s) + '</span>'; }).join('');
    var weapons = (c.weapons || []).map(function (s) { return '<span class="chip chip-accent">' + esc(s) + '</span>'; }).join('');
    var inv = Object.keys(c.inventory || {}).filter(function (k) { return c.inventory[k] > 0; }).map(function (k) {
      return '<div class="inv-row"><span>' + esc(k) + '</span><span>×' + c.inventory[k] + '</span></div>';
    }).join('');
    var cond = (c.conditions || []).map(function (k) { return '<span class="condition">' + esc(CONDITION_RU[k] || k) + '</span>'; }).join('');
    var turn = st.turn;

    var B = {
      hero: '<div class="sheet-head"><span class="sheet-sigil">' + sigil(sigilForClass(c.class)) + '</span>' +
        '<div><div class="sheet-name">' + esc(c.name) + '</div><div class="sheet-role">' + esc(classRu(c.class)) + ' · ' + c.level + ' уровень</div></div></div>' +
        '<div class="mini-stats"><div class="mini-stat"><b>' + c.ac + '</b><small>КД</small></div>' +
          '<div class="mini-stat"><b>' + (c.speed || 30) + '</b><small>скорость</small></div>' +
          '<div class="mini-stat"><b>' + (c.xp || 0) + '</b><small>опыт</small></div></div>' +
        (c.goal ? '<p class="sheet-goal">' + esc(c.goal) + '</p>' : ''),
      hp: '<div class="hp-row"><span>Хиты</span><b>' + c.hp.current + ' / ' + c.hp.max + '</b></div>' +
        '<div class="hp-track"><div class="hp-fill' + hpClass + '" style="width:' + pct + '%"></div></div>' +
        (cond ? '<div class="conditions">' + cond + '</div>' : ''),
      abilities: '<div class="abilities">' + abilities + '</div>',
      turn: '<div class="feature-row"><span>Действие</span><span class="uses">' + turn.actions + '</span></div>' +
        '<div class="feature-row"><span>Бонусное</span><span class="uses">' + turn.bonus + '</span></div>',
      resources: (slots || features || passives)
        ? slots + features + (passives ? '<div class="chips" style="margin-top:6px">' + passives + '</div>' : '')
        : '<span class="empty-line">пусто</span>',
      spells: spells || '<span class="empty-line">нет известных заклинаний</span>',
      inventory: (weapons ? '<div class="chips" style="margin-bottom:9px">' + weapons + '</div>' : '') +
        '<div class="inv-list">' + (inv || '<span class="empty-line">пусто</span>') + '</div>' +
        '<div class="feature-row" style="margin-top:9px"><span>Кошелёк</span><span class="uses">' + esc(c.gold) + ' золотых</span></div>'
    };

    var order = ((S.layout && S.layout.left) || []).map(function (w) { return w.id; });
    var meta = {};
    ((S.layout && S.layout.left) || []).forEach(function (w) { meta[w.id] = w; });
    var shown = [];
    order.forEach(function (id) { if (B[id] && shown.indexOf(id) < 0) { shown.push(id); } });
    Object.keys(B).forEach(function (id) { if (shown.indexOf(id) < 0) { shown.push(id); } });

    $('#sheet').innerHTML =
      '<button type="button" class="mobile-close button button-outline" data-close="sheet">Закрыть лист</button>' +
      shown.map(function (id) {
        var m = meta[id] || {size: 'normal', collapsed: false, title: null};
        var collapsed = (id in widgetCollapsed) ? widgetCollapsed[id] : (m.collapsed === true);
        return '<section class="w size-' + m.size + (collapsed ? ' collapsed' : '') + '" data-w="' + id + '">' +
          '<h4 class="wt">' + esc(m.title || TITLES[id]) + '</h4><div class="wb">' + B[id] + '</div></section>';
      }).join('');
    $$('#sheet .wt').forEach(function (h) {
      h.addEventListener('click', function () {
        var w = h.parentElement, id = w.getAttribute('data-w');
        widgetCollapsed[id] = w.classList.toggle('collapsed');
      });
    });
  }

  /* ---------- лента ---------- */
  function renderFeed() {
    if (!S.campaign) { return; }
    var st = S.campaign.state, d = S.campaign;
    var html = '<div class="feed-inner">';
    if (!S.turns.length) {
      var sugg = ['Осматриваюсь внимательно.', 'Кто здесь?', 'Проверяю выходы.'];
      if ((st.location.enemies || []).some(function (e) { return e.hp > 0; })) { sugg = ['Атакую ближайшего.', 'Пью зелье лечения.', 'Отступаю.' ]; }
      html += '<div class="scene-intro"><span class="eyebrow">начало истории</span><h2>' + esc(d.scenario ? d.scenario.title : st.location.title) + '</h2>' +
        '<p class="intro">' + esc((d.scenario && d.scenario.intro) || st.location.description) + '</p>' +
        '<p class="goal"><b>Цель:</b> ' + esc((d.scenario && d.scenario.goal) || st.character.goal || '') + '</p>' +
        '<div class="suggestions">' + sugg.map(function (s) { return '<button type="button" class="suggestion" data-fill="' + esc(s) + '">' + esc(s) + '</button>'; }).join('') + '</div></div>';
    }
    S.turns.forEach(function (turn, i) {
      html += '<article class="exchange' + (S.selectedTurn && S.selectedTurn.trace_id === turn.trace_id ? ' selected' : '') + (turn.error ? ' error-card' : '') + '" data-why="' + i + '">' +
        '<div class="player-note"><span><b>' + esc(st.character.name) + '</b>' + esc(turn.action) + '</span></div>' +
        turnHead(turn) + '<div class="prose">' + esc(turn.narration || '') + '</div>' + turnMeta(turn) +
      '</article>';
    });
    if (S.lastError) {
      html += '<article class="exchange error-card"><div class="player-note"><span><b>' + esc(st.character.name) + '</b>' + esc(S.lastError.action) + '</span></div>' +
        '<div class="why-head"><span class="verdict error">ошибка</span><span class="turn-mode">ход не завершён</span></div>' +
        '<p class="prose" style="font-family:var(--sans);font-size:13px;color:var(--danger)">' + esc(S.lastError.message) + '</p>' +
        '<div class="retry-row"><button type="button" class="button button-outline" data-retry="last">Повторить</button></div></article>';
    }
    html += '</div>';
    $('#feed').innerHTML = html;
  }
  function turnHead(turn) {
    var verdict = turn.error ? 'error' : turn.verdict;
    var badge = turn.mode === 'single' && !turn.error
      ? '<span class="verdict single">один агент</span>'
      : '<span class="verdict ' + esc(verdict || 'allowed') + '">' + esc(VERDICT_RU[verdict] || verdict || '') + '</span>';
    return '<div class="turn-head">' + badge + '<span class="turn-mode">' + esc(MODE_RU[turn.mode] || '') + '</span>' +
      '<span class="turn-trace">' + esc(turn.trace_id || '') + '</span></div>';
  }
  function diceSummary(turn) {
    var parts = [];
    (turn.tool_calls || []).forEach(function (call) {
      var r = call.result || {};
      if (r.d20 && r.d20.used != null) { parts.push('d20 ' + r.d20.used); }
      if (r.total != null && r.dc != null) { parts.push(r.total + ' / СЛ ' + r.dc); }
      if (r.damage != null && r.damage !== false) { parts.push('урон ' + r.damage); }
      if (r.roll && r.roll.total != null) { parts.push(r.roll.expr + ' = ' + r.roll.total); }
    });
    var unique = [];
    parts.forEach(function (p) { if (unique.indexOf(p) < 0) { unique.push(p); } });
    return unique.slice(0, 4).join(' · ') || (turn.mode === 'single' ? 'свободное действие' : 'без механики');
  }
  function turnMeta(turn) {
    var rules = (turn.rules || []).length, tools = (turn.tool_calls || []).length;
    return '<div class="turn-meta"><span class="roll">' + esc(diceSummary(turn)) + '</span>' +
      '<span>' + rules + ' ' + plural(rules, 'правило', 'правила', 'правил') + '</span>' +
      '<span>' + tools + ' ' + plural(tools, 'вызов', 'вызова', 'вызовов') + '</span>' +
      '<span>' + (turn.latency_s != null ? turn.latency_s + ' c' : '') + '</span>' +
      '<button type="button" class="link" data-why="' + S.turns.indexOf(turn) + '">Обоснование →</button></div>' +
      turnSources(turn);
  }
  function turnSources(turn) {
    var rules = turn.rules || [];
    if (!rules.length) { return ''; }
    return '<div class="turn-sources"><span>Источники:</span>' + rules.slice(0, 6).map(function (r) {
      return '<button type="button" class="source-chip" data-why="' + S.turns.indexOf(turn) + '" title="' + esc(r.text ? r.text.slice(0, 220) : '') + '">§ ' +
        esc(r.title || r.id) + ' <code>' + esc(r.id) + '</code></button>';
    }).join('') + '</div>';
  }

  /* ---------- ход ---------- */
  function addLoadingCard(action) {
    var inner = $('#feed .feed-inner');
    var player = document.createElement('div');
    player.className = 'player-note';
    player.innerHTML = '<span><b>' + esc(S.campaign.state.character.name) + '</b>' + esc(action) + '</span>';
    inner.appendChild(player);
    var stages = S.mode === 'single'
      ? [['rules', 'Сверяю правила'], ['single', 'Мастер ведёт сцену'], ['enemies', 'Ход врагов']]
      : [['rules', 'Сверяю правила'], ['arbiter', 'Арбитр проверяет заявку'], ['enemies', 'Ход врагов'], ['narrator', 'Рассказчик пишет сцену']];
    var card = document.createElement('article');
    card.className = 'exchange processing';
    card.innerHTML = '<div class="processing-title"><span class="spinner"></span> Мастер ведёт ход</div>' +
      '<ol class="stages">' + stages.map(function (s) {
        return '<li class="stage" data-stage="' + s[0] + '"><span class="mark"></span><span>' + s[1] + '</span><span class="stage-detail"></span></li>';
      }).join('') + '</ol><div class="live-tools"></div><div class="live-prose"></div>';
    inner.appendChild(card);
    scrollBottom();
    return {card: card, player: player};
  }
  function updateStage(loading, ev) {
    var key = ev.stage === 'agent' ? (S.mode === 'single' ? 'single' : 'arbiter') : ev.stage;
    var li = loading.card.querySelector('[data-stage="' + key + '"]');
    if (!li) { return; }
    if (ev.status === 'run') { li.classList.add('running'); li.classList.remove('done'); }
    else { li.classList.remove('running'); li.classList.add('done'); }
    var det = li.querySelector('.stage-detail');
    if (ev.detail != null) { det.textContent = Array.isArray(ev.detail) ? ev.detail.join(', ') : String(ev.detail); }
  }
  function addLiveTool(loading, ev) {
    var box = loading.card.querySelector('.live-tools');
    var chip = document.createElement('span');
    chip.className = 'tool-chip' + (ev.ok === false ? ' fail' : '');
    chip.textContent = ev.name + (ev.auto ? ' · авто' : '') + (ev.ok === false ? ' ✕' : ' ✓');
    chip.title = ev.message || '';
    box.appendChild(chip);
  }
  async function sendTurn(retry) {
    if (S.busy || !S.campaign) { return; }
    var action = (retry || $('#action').value || '').trim();
    if (!action) { $('#action').focus(); return; }
    var remember = action.match(/^\s*(?:запомни(?:те)?|запомнить)(?=[\s,:\u2014-])[\s,:\u2014-]*(.+)$/i); // \b в JS не видит кириллицу
    if (remember) { $('#action').value = ''; await proposeMemory(remember[1]); return; }
    S.busy = true; S.lastError = null;
    $('#action').value = '';
    $('#send').disabled = true; $('#send').querySelector('span').textContent = 'Идёт…';
    var loading = addLoadingCard(action);
    try { await streamTurn(action, loading); }
    catch (e) {
      loading.card.remove();
      S.lastError = {action: action, message: e.message};
      renderFeed(); scrollBottom();
      if (!$('#action').value) { $('#action').value = action; }
    }
    finally {
      S.busy = false; $('#send').disabled = false;
      $('#send').querySelector('span').textContent = 'Ход';
      $('#action').focus();
    }
  }
  /* ---------- память: запись в профиль только после подтверждения ---------- */
  async function proposeMemory(text) {
    var inner = $('#feed .feed-inner');
    if (!inner) { return; }
    var card = document.createElement('article');
    card.className = 'exchange memory-proposal';
    try {
      var r = await api('/api/profile/proposals', {method: 'POST', body: JSON.stringify({text: text})});
      card.innerHTML = r.ok
        ? '<div class="turn-head"><span class="verdict partial">память</span><span class="turn-mode">нужно подтверждение</span></div>' +
          '<p>Запомнить в профиль: «' + esc(r.note) + '»? Сведения будут доступны мастеру во всех кампаниях.</p>' +
          '<div class="memory-actions"><button type="button" class="button button-primary" data-mem-confirm="' + esc(r.id) + '">Сохранить</button>' +
          '<button type="button" class="button button-outline" data-mem-discard="' + esc(r.id) + '">Не сохранять</button></div>'
        : '<p class="error-text">' + esc(r.message) + '</p>';
    } catch (e) { card.innerHTML = '<p class="error-text">Не удалось: ' + esc(e.message) + '</p>'; }
    inner.appendChild(card); scrollBottom();
  }
  document.addEventListener('click', async function (e) {
    var ok = e.target.closest('[data-mem-confirm]'), no = e.target.closest('[data-mem-discard]');
    if (!ok && !no) { return; }
    var card = (ok || no).closest('.memory-proposal'), id = (ok || no).getAttribute(ok ? 'data-mem-confirm' : 'data-mem-discard');
    try {
      await api('/api/profile/proposals/' + encodeURIComponent(id) + (ok ? '/confirm' : '/discard'), {method: 'POST'});
      card.querySelector('.memory-actions').outerHTML = ok
        ? '<p class="memory-done">✓ Сохранено в профиль (меню ⋯ → Профиль: посмотреть, исправить, удалить).</p>'
        : '<p class="memory-done">Не сохранено — в памяти ничего не изменилось.</p>';
    } catch (err) { toast('Не удалось: ' + err.message, 'bad'); }
  });

  async function streamTurn(action, loading) {
    var resp = await fetch('/api/campaigns/' + encodeURIComponent(S.campaign.id) + '/turn', {
      method: 'POST', headers: {'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
      body: JSON.stringify({action: action, mode: S.mode})
    });
    if (!resp.ok) {
      var msg = resp.status + ' ' + resp.statusText;
      try { var body = await resp.json(); if (body.detail) { msg = body.detail; } } catch (e) { /* */ }
      throw new Error(msg);
    }
    if (!resp.body) { finalizeTurn(loading, await resp.json()); return; }
    var reader = resp.body.getReader(), decoder = new TextDecoder(), buffer = '', finished = false;
    while (true) {
      var chunk = await reader.read();
      if (chunk.done) { break; }
      buffer += decoder.decode(chunk.value, {stream: true});
      var idx;
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        var raw = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        var ev = parseSSE(raw);
        if (!ev) { continue; }
        handleEvent(ev, loading);
        if (ev.type === 'done') { finished = true; return; }
      }
    }
    if (!finished) { throw new Error('поток прервался до завершения хода'); }
  }
  function parseSSE(raw) {
    var lines = raw.split('\n'), data = [];
    lines.forEach(function (line) { if (line.indexOf('data:') === 0) { data.push(line.slice(5).trim()); } });
    if (!data.length) { return null; }
    try { return JSON.parse(data.join('\n')); } catch (e) { return null; }
  }
  function handleEvent(ev, loading) {
    if (ev.type === 'stage') { updateStage(loading, ev); }
    else if (ev.type === 'tool') { addLiveTool(loading, ev); }
    else if (ev.type === 'verdict') {
      var head = loading.card.querySelector('.processing-title');
      if (head) { head.innerHTML = '<span class="verdict ' + esc(ev.verdict || 'allowed') + '">' + esc(VERDICT_RU[ev.verdict] || '') + '</span><span class="turn-mode">' + esc(ev.rationale || '') + '</span>'; }
    }
    else if (ev.type === 'narration') {
      var prose = loading.card.querySelector('.live-prose');
      if (prose) { prose.textContent = ev.text; }
      scrollBottom();
    }
    else if (ev.type === 'state') {
      S.campaign.state = ev.state; renderSheet(); renderScene(); renderHeader();
    }
    else if (ev.type === 'error') { loading.error = ev.message; }
    else if (ev.type === 'done') { finalizeTurn(loading, ev.turn); }
  }
  function finalizeTurn(loading, turn) {
    if (turn.requires_confirm) {
      S.pendingTurn = {pending_id: turn.pending_id, turn: turn};
      S.campaign.state = turn.state;
      renderSheet(); renderScene(); renderHeader();
      var card = loading.card;
      card.classList.remove('processing');
      card.innerHTML =
        '<div class="pending-banner">⚑ Требуется подтверждение</div>' +
        '<div class="msg gm">' + esc(turn.narration) + '</div>' +
        '<div class="pending-actions">' +
        '<button type="button" class="button button-primary" id="confirm-btn">Подтвердить</button>' +
        '<button type="button" class="button button-outline" id="discard-btn">Отмена</button></div>';
      $('#confirm-btn').addEventListener('click', confirmTurn);
      $('#discard-btn').addEventListener('click', discardTurn);
      scrollBottom();
      return;
    }
    if (loading && loading.card) { loading.card.remove(); }
    S.campaign.state = turn.state;
    S.turns.push(turn); S.selectedTurn = turn; S.lastError = null;
    renderFeed(); renderSheet(); renderScene(); renderHeader(); renderWhy(turn); renderQuick();
    if (S.tab === 'journal') { refreshJournal(); }
    scrollBottom(); loadCampaigns();
  }

  async function confirmTurn() {
    var p = S.pendingTurn;
    if (!p || !S.campaign) { return; }
    var btn = $('#confirm-btn'); if (btn) { btn.disabled = true; btn.textContent = 'Применяю…'; }
    try {
      var turn = await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) +
        '/turn/' + encodeURIComponent(p.pending_id) + '/confirm', {method: 'POST', body: '{}'});
      S.pendingTurn = null;
      S.campaign.state = turn.state;
      S.turns.push(turn); S.selectedTurn = turn; S.lastError = null;
      renderFeed(); renderSheet(); renderScene(); renderHeader(); renderWhy(turn); renderQuick();
      if (S.tab === 'journal') { refreshJournal(); }
      scrollBottom(); loadCampaigns();
    } catch (e) { toast('Не удалось подтвердить: ' + e.message, 'bad'); }
  }

  async function discardTurn() {
    var p = S.pendingTurn;
    if (!p || !S.campaign) { return; }
    try {
      await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) +
        '/turn/' + encodeURIComponent(p.pending_id) + '/discard', {method: 'POST', body: '{}'});
      S.pendingTurn = null;
      var c = await api('/api/campaigns/' + encodeURIComponent(S.campaign.id));
      S.campaign.state = c.state;
      renderFeed(); renderSheet(); renderScene(); renderHeader();
      loadCampaigns();
      scrollBottom();
    } catch (e) { toast('Не удалось отменить: ' + e.message, 'bad'); }
  }

  /* ---------- вкладки ---------- */
  function setTab(name) {
    S.tab = name;
    $$('.tab').forEach(function (b) {
      var active = b.getAttribute('data-tab') === name;
      b.classList.toggle('active', active);
      b.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    $$('.tab-pane').forEach(function (p) { p.classList.toggle('active', p.getAttribute('data-pane') === name); });
    if (name === 'journal') { refreshJournal(); }
    if (name === 'memory') { renderMemory(); }
  }
  function renderMemory() { DC.panels.memory(); }

  async function editMemory(index) {
    if (!S.campaign) { return; }
    var cur = prompt('Исправить факт летописи:', (S.campaign.state && (S.campaign.state.chronicle || [])[index]) || '');
    if (cur == null || !cur.trim()) { return; }
    try {
      await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) + '/memory/' + index,
        {method: 'PUT', body: JSON.stringify({fact: cur.trim()})});
      renderMemory();
      toast('Факт обновлён.');
    } catch (e) { toast('Не удалось изменить: ' + e.message, 'bad'); }
  }

  async function deleteMemory(index) {
    if (!S.campaign) { return; }
    if (!window.confirm('Удалить факт из летописи?')) { return; }
    try {
      await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) + '/memory/' + index, {method: 'DELETE'});
      renderMemory();
      toast('Факт удалён.');
    } catch (e) { toast('Не удалось удалить: ' + e.message, 'bad'); }
  }
  async function refreshJournal() {
    if (!S.campaign) { return; }
    try {
      S.journal = await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) + '/journal');
      renderJournal();
    } catch (e) { toast('Журнал: ' + e.message, 'bad'); }
  }
  function renderWhy(turn) { DC.panels.why(turn); }
  function renderScene() { DC.panels.scene(); }
  function renderJournal() { DC.panels.journal(); }

  function renderQuick() {
    var box = $('#quick');
    if (!box || !S.campaign) { return; }
    var custom = (S.layout && S.layout.quick_actions) || [];
    if (custom.length) {
      box.innerHTML = custom.map(function (a) {
        return '<button type="button" data-fill="' + esc(a) + '">' + esc(a) + '</button>';
      }).join('');
      return;
    }
    var st = S.campaign.state, c = st.character;
    var enemies = (st.location.enemies || []).filter(function (e) { return e.hp > 0; });
    var actions = [];
    if (enemies.length) {
      actions.push(['Атаковать…', 'Атакую ']);
      if ((c.spells_known || []).length) { actions.push(['Заклинание…', 'Применяю заклинание ']); }
      actions.push(['Зелье', 'Пью зелье лечения.']);
      actions.push(['Завершить ход', 'Завершаю ход.']);
    } else {
      actions = [['Осмотреться', 'Осматриваюсь внимательно.'], ['Обыскать', 'Обыскиваю локацию.'], ['Идти…', 'Иду в '], ['Короткий отдых', 'Устраиваю короткий отдых.']];
    }
    box.innerHTML = actions.map(function (a) { return '<button type="button" data-fill="' + esc(a[1]) + '">' + esc(a[0]) + '</button>'; }).join('');
  }

  function openMap() {
    if (S.campaign) { DC.map.open(S.campaign.world, S.campaign.state); }
  }

  /* ---------- модалка/справка ---------- */
  function openHelp() {
    $('#modal-title').textContent = 'Как это работает';
    var h = S.health || {}, gm = h.gm || {};
    var provider = gm.provider === 'demo' ? 'офлайн-демо без LLM.'
      : gm.provider === 'cloud' ? 'облачная модель ' + esc(gm.model || '') + '.'
      : gm.provider === 'ollama' ? 'локальная Ollama, модель ' + esc(gm.model || '') + '.' : 'неизвестно.';
    $('#modal-body').innerHTML =
      '<p>Три роли делят ответственность: <b>Арбитр</b> сверяет заявку с правилами, <b>движок</b> меняет хиты, инвентарь и ячейки, <b>Рассказчик</b> пишет сцену уже по готовым фактам.</p>' +
      '<h3>Вердикты</h3><ul><li><b>Разрешено</b> — заявка проведена через движок.</li><li><b>Частично</b> — допустимая часть выполнена, остальное отклонено.</li><li><b>Отказ</b> — по правилам нельзя, состояние не изменилось.</li></ul>' +
      '<h3>Карта</h3><p>Кнопка «Карта» в шапке открывает атлас. Колесо мыши или кнопки +/− меняют масштаб, перетаскивание двигает карту, клик по комнате показывает описание. «Вписать» возвращает обзор.</p>' +
      '<h3>Режимы</h3><p>«Арбитр + Рассказчик» — основная архитектура. «Один агент» — бейзлайн для сравнения.</p>' +
      '<h3>Горячие клавиши</h3><p>Enter — отправить, Shift+Enter — новая строка. На карте: +/− масштаб, 0 — вписать, стрелки — сдвиг, Esc — закрыть.</p>' +
      '<h3>Что подключено</h3><p>' + provider + '</p>' +
      '<p class="micro">Кампании и журнал лежат в SQLite. Перезапуск сервера не теряет прогресс.</p>';
    $('#modal').hidden = false;
    $('#modal-close').focus();
  }
  function closeModal() { $('#modal').hidden = true; }

  /* ---------- профиль ---------- */
  async function openProfile() {
    $('#modal-title').textContent = 'Профиль';
    var p = {name: '', notes: []};
    try { p = await api('/api/profile'); } catch (e) { /* пусто */ }
    $('#modal-body').innerHTML =
      '<p class="micro">Эти сведения о вас сохраняются между кампаниями и после перезапуска.</p>' +
      '<label class="field"><span>Имя</span><input id="profile-name" type="text" maxlength="80" value="' + esc(p.name || '') + '"></label>' +
      '<label class="field"><span>Заметки и предпочтения (по одной в строке)</span>' +
      '<textarea id="profile-notes" rows="6" placeholder="люблю мрачные истории">' + esc((p.notes || []).join('\n')) + '</textarea></label>' +
      '<div class="modal-actions"><button type="button" class="button button-primary" id="profile-save">Сохранить</button></div>';
    $('#modal').hidden = false;
    $('#profile-save').addEventListener('click', saveProfile);
  }

  async function saveProfile() {
    var name = (($('#profile-name') && $('#profile-name').value) || '').trim();
    var notes = (($('#profile-notes') && $('#profile-notes').value) || '').split('\n')
      .map(function (s) { return s.trim(); }).filter(Boolean);
    try {
      await api('/api/profile', {method: 'PUT', body: JSON.stringify({name: name, notes: notes})});
      toast('Профиль сохранён.');
      closeModal();
    } catch (e) { toast('Не удалось сохранить: ' + e.message, 'bad'); }
  }

  /* ---------- оформление ---------- */
  function openDesign() {
    if (!S.campaign) { toast('Сначала откройте кампанию.', 'bad'); return; }
    $('#modal-title').textContent = 'Оформление интерфейса';
    $('#modal-body').innerHTML =
      '<p class="micro">Опишите словами, каким хотите видеть экран. Оформитель меняет только вид — правила и состояние игры ему недоступны.</p>' +
      '<label class="field"><span>Описание</span>' +
      '<textarea id="design-desc" rows="4" maxlength="1000" placeholder="Например: светлая тема как пергамент, хиты крупно, заклинания наверх, кнопки «осмотреться» и «атаковать гоблина»"></textarea></label>' +
      '<div class="modal-actions">' +
        '<button type="button" class="button button-primary" id="design-go">Собрать</button>' +
        '<button type="button" class="button button-outline" id="design-reset">Сбросить</button></div>' +
      '<div class="design-status" id="design-status">Оформитель собирает только раскладку из готовых виджетов.</div>';
    $('#modal').hidden = false;
    $('#design-go').addEventListener('click', function () { designUI('POST'); });
    $('#design-reset').addEventListener('click', function () { designUI('DELETE'); });
    $('#design-desc').addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { designUI('POST'); }
    });
    $('#design-desc').focus();
  }

  async function designUI(method) {
    if (!S.campaign) { return; }
    var status = $('#design-status'), go = $('#design-go'), reset = $('#design-reset');
    var desc = $('#design-desc').value.trim();
    if (method === 'POST' && !desc) {
      status.className = 'design-status bad'; status.textContent = 'Опишите, что поменять.';
      return;
    }
    if (go) { go.disabled = true; }
    if (reset) { reset.disabled = true; }
    status.className = 'design-status';
    status.textContent = method === 'POST' ? 'Оформитель собирает экран…' : 'Сбрасываю…';
    try {
      var body = method === 'POST' ? JSON.stringify({description: desc}) : undefined;
      var r = await api('/api/campaigns/' + encodeURIComponent(S.campaign.id) + '/ui', {method: method, body: body});
      if (r.ok === false) {
        status.className = 'design-status bad';
        status.textContent = r.error || 'Не удалось изменить оформление.';
      } else {
        setLayout(r.layout, r.customized);
        renderSheet();
        status.textContent = (r.layout && r.layout.notes) || (method === 'DELETE' ? 'Оформление сброшено.' : 'Готово.');
      }
    } catch (e) {
      status.className = 'design-status bad';
      status.textContent = e.message;
    } finally {
      if (go) { go.disabled = false; }
      if (reset) { reset.disabled = false; }
    }
  }

  /* ---------- создание героя ---------- */
  var POINT_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9};
  var POINT_BUDGET = 27;
  var CLASS_META = {
    fighter: {ac: 16, dex: false, die: 10, avg: 6},
    wizard: {ac: 10, dex: true, die: 6, avg: 4},
    rogue: {ac: 11, dex: true, die: 8, avg: 5},
    cleric: {ac: 16, dex: false, die: 8, avg: 5}
  };

  function heroAbilities() {
    var out = {};
    Object.keys(ABILITY_RU).forEach(function (a) {
      var el = $('#hero-form').querySelector('.pb-val[data-ab="' + a + '"]');
      out[a] = parseInt(el.textContent, 10);
    });
    return out;
  }

  function refreshHeroPreview() {
    var ab = heroAbilities();
    var used = 0;
    Object.keys(ABILITY_RU).forEach(function (a) { used += POINT_COST[ab[a]] || 0; });
    $('#points-left').textContent = POINT_BUDGET - used;
    var cls = $('#hero-class').value, level = parseInt($('#hero-level').value || '1', 10);
    var meta = CLASS_META[cls];
    var conMod = Math.floor((ab.con - 10) / 2), dexMod = Math.floor((ab.dex - 10) / 2);
    $('#preview-ac').textContent = meta.ac + (meta.dex ? dexMod : 0);
    $('#preview-hp').textContent = Math.max(1, meta.die + (level - 1) * meta.avg + level * conMod);
  }

  function openHeroForm() {
    $('#modal-title').textContent = 'Создать героя';
    var rows = Object.keys(ABILITY_RU).map(function (a) {
      return '<div class="pb-row"><span class="pb-label">' + ABILITY_RU[a] + '</span>' +
        '<button type="button" class="pb-btn" data-ab="' + a + '" data-d="-1" aria-label="Убавить">−</button>' +
        '<b class="pb-val" data-ab="' + a + '">8</b>' +
        '<button type="button" class="pb-btn" data-ab="' + a + '" data-d="1" aria-label="Прибавить">+</button></div>';
    }).join('');
    $('#modal-body').innerHTML =
      '<form id="hero-form" autocomplete="off">' +
      '<label class="field"><span>Имя</span><input name="name" maxlength="40" required placeholder="Как зовут героя"></label>' +
      '<div class="row2"><label class="field"><span>Класс</span><select name="class" id="hero-class">' +
      '<option value="fighter">Воин</option><option value="wizard" selected>Волшебник</option>' +
      '<option value="rogue">Плут</option><option value="cleric">Жрец</option></select></label>' +
      '<label class="field"><span>Уровень</span><input name="level" id="hero-level" type="number" min="1" max="5" value="1"></label></div>' +
      '<fieldset class="abilities-set"><legend>Характеристики — покупка очков</legend>' +
      '<div class="pointbuy">' + rows + '</div>' +
      '<div class="point-left">Осталось очков: <b id="points-left">27</b></div></fieldset>' +
      '<div class="preview">КД: <b id="preview-ac">12</b> · Хиты: <b id="preview-hp">7</b></div>' +
      '<div class="modal-actions"><button type="button" class="button button-outline" id="hero-cancel">Отмена</button>' +
      '<button type="submit" class="button button-primary">Создать</button></div>' +
      '</form>';
    $('#hero-form').addEventListener('submit', submitHeroForm);
    $('#hero-cancel').addEventListener('click', closeModal);
    $('#hero-form').addEventListener('click', function (e) {
      var b = e.target.closest('.pb-btn');
      if (!b) { return; }
      var a = b.getAttribute('data-ab'), d = parseInt(b.getAttribute('data-d'), 10);
      var el = $('#hero-form').querySelector('.pb-val[data-ab="' + a + '"]');
      var v = parseInt(el.textContent, 10) + d;
      if (v < 8 || v > 15) { return; }
      el.textContent = v;
      refreshHeroPreview();
    });
    $('#hero-class').addEventListener('change', refreshHeroPreview);
    $('#hero-level').addEventListener('input', refreshHeroPreview);
    $('#modal').hidden = false;
    refreshHeroPreview();
    $('#hero-form').querySelector('input[name=name]').focus();
  }

  async function submitHeroForm(e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    var payload = {
      name: fd.get('name'), class: fd.get('class'),
      level: parseInt(fd.get('level') || '1', 10),
      abilities: heroAbilities()
    };
    var btn = e.target.querySelector('button[type=submit]');
    btn.disabled = true; btn.textContent = 'Сохраняю…';
    try {
      var created = await api('/api/characters', {method: 'POST', body: JSON.stringify(payload)});
      S.catalog = await api('/api/catalog');
      S.hero = created.id;
      localStorage.setItem('dc.hero', created.id);
      closeModal();
      renderStart();
      toast('Герой «' + created.name + '» создан.');
    } catch (err) {
      toast('Не удалось создать: ' + err.message, 'bad');
      btn.disabled = false; btn.textContent = 'Создать';
    }
  }

  /* ---------- удаление ---------- */
  async function deleteCampaign() {
    if (!S.campaign) { return; }
    if (!window.confirm('Удалить кампанию «' + S.campaign.name + '» вместе с журналом?')) { return; }
    try { await api('/api/campaigns/' + encodeURIComponent(S.campaign.id), {method: 'DELETE'}); toast('Кампания удалена.'); goStart(); }
    catch (e) { toast('Не удалось удалить: ' + e.message, 'bad'); }
  }

  /* ---------- события ---------- */
  function bind() {
    $('#start-btn').addEventListener('click', startCampaign);
    $('#start-top').addEventListener('click', startCampaign);
    $('#generate-btn').addEventListener('click', generateWorld);
    $('#home-btn').addEventListener('click', goStart);
    $('#help-start').addEventListener('click', openHelp);
    $('#profile-start').addEventListener('click', openProfile);
    $('#new-hero-btn').addEventListener('click', openHeroForm);
    $('#modal-close').addEventListener('click', closeModal);
    $('#modal').addEventListener('click', function (e) { if (e.target === $('#modal')) { closeModal(); } });
    $('#send').addEventListener('click', function () { sendTurn(null); });
    $('#action').addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendTurn(null); }
    });
    $('#map-btn').addEventListener('click', openMap);
    $$('#theme-toggle-start, #theme-toggle-game').forEach(function (b) {
      b.addEventListener('click', function () { setTheme(document.documentElement.getAttribute('data-theme') === 'night' ? 'paper' : 'night'); });
    });
    $('#brand-home').addEventListener('click', function (e) { e.preventDefault(); goStart(); });

    document.addEventListener('click', function (e) {
      var hero = e.target.closest('[data-hero]');
      if (hero) { selectHero(hero.getAttribute('data-hero')); return; }
      var scenario = e.target.closest('[data-scenario]');
      if (scenario) { selectScenario(scenario.getAttribute('data-scenario')); return; }
      var campaign = e.target.closest('[data-campaign]');
      if (campaign) { openCampaign(campaign.getAttribute('data-campaign')); return; }
      var tab = e.target.closest('.tab');
      if (tab) { setTab(tab.getAttribute('data-tab')); return; }
      var mode = e.target.closest('[data-mode]');
      if (mode) { setMode(mode.getAttribute('data-mode')); return; }
      var menu = e.target.closest('[data-menu]');
      if (menu) {
        var act = menu.getAttribute('data-menu'), details = $('#game-menu');
        if (details) { details.open = false; }
        if (act === 'map') { openMap(); } else if (act === 'help') { openHelp(); }
        else if (act === 'profile') { openProfile(); }
        else if (act === 'design') { openDesign(); }
        else if (act === 'new') { goStart(); } else if (act === 'delete') { deleteCampaign(); }
        return;
      }
      var mobile = e.target.closest('[data-mobile]');
      if (mobile) {
        var which = mobile.getAttribute('data-mobile');
        if (which === 'map') { openMap(); return; }
        var openClass = which === 'sheet' ? 'sheet-open' : 'inspector-open';
        var other = which === 'sheet' ? 'inspector-open' : 'sheet-open';
        document.body.classList.remove(other);
        document.body.classList.toggle(openClass);
        return;
      }
      var close = e.target.closest('[data-close]');
      if (close) { document.body.classList.remove(close.getAttribute('data-close') + '-open'); return; }
      var fill = e.target.closest('[data-fill]');
      if (fill) { var input = $('#action'); input.value = fill.getAttribute('data-fill'); input.focus(); return; }
      var retry = e.target.closest('[data-retry]');
      if (retry) {
        var val = retry.getAttribute('data-retry');
        var text = val === 'last' ? (S.lastError && S.lastError.action) : decodeURIComponent(val);
        if (text) { sendTurn(text); }
        return;
      }
      if (e.target.closest('[data-open-map]')) { openMap(); return; }
      if (e.target.closest('[data-journal-refresh]')) { refreshJournal(); return; }
      var memEdit = e.target.closest('[data-mem-edit]');
      if (memEdit) { editMemory(Number(memEdit.getAttribute('data-mem-edit'))); return; }
      var memDel = e.target.closest('[data-mem-del]');
      if (memDel) { deleteMemory(Number(memDel.getAttribute('data-mem-del'))); return; }
      var why = e.target.closest('[data-why]');
      if (why) {
        var i = Number(why.getAttribute('data-why'));
        if (!isNaN(i) && S.turns[i]) { S.selectedTurn = S.turns[i]; renderFeed(); renderWhy(S.selectedTurn); } // чат остаётся открытым; обоснование — во вкладке
        return;
      }
      var card = e.target.closest('.exchange[data-why]');
      if (card) {
        var n = Number(card.getAttribute('data-why'));
        if (!isNaN(n) && S.turns[n]) { S.selectedTurn = S.turns[n]; renderFeed(); renderWhy(S.selectedTurn); }
      }
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { closeModal(); document.body.classList.remove('sheet-open', 'inspector-open'); }
    });
    window.addEventListener('hashchange', function () {
      var m = location.hash.match(/^#c=([a-z0-9_-]+)/i);
      if (m && (!S.campaign || S.campaign.id !== m[1])) { openCampaign(m[1]); }
    });
  }

  async function boot() {
    bind(); applyIcons();
    setTheme(localStorage.getItem('dc.theme') || 'paper');
    setMode(localStorage.getItem('dc.mode') || 'multi', true);
    refreshHealth();
    try { S.catalog = await api('/api/catalog'); } catch (e) { toast('Каталог недоступен: ' + e.message, 'bad'); }
    try { S.campaigns = await api('/api/campaigns'); } catch (e) { S.campaigns = []; }
    if (S.catalog) {
      var savedHero = localStorage.getItem('dc.hero'), savedScenario = localStorage.getItem('dc.scenario');
      var heroOk = S.catalog.heroes.some(function (h) { return h.id === savedHero; });
      S.hero = heroOk ? savedHero : (S.catalog.heroes[0] ? S.catalog.heroes[0].id : null);
      var scOk = S.catalog.scenarios.some(function (s) { return s.id === savedScenario; });
      S.scenario = scOk ? savedScenario : recommendedScenario(S.hero);
    }
    renderStart();
    var m = location.hash.match(/^#c=([a-z0-9_-]+)/i);
    if (m) { openCampaign(m[1]); }
    setInterval(refreshHealth, 45000);
  }
  document.addEventListener('DOMContentLoaded', boot);
})();