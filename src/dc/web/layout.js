/* Dungeon Council — настраиваемая раскладка игрового экрана.
   Колонки: лист | комната | история+обоснование. Границы тянутся мышью, двойной клик сворачивает панель,
   стороны можно поменять (меню ⋯). Всё запоминается в localStorage этого браузера. */
(function () {
  'use strict';
  var KEY = 'dc.layout.v1';
  var DEF = {sheet: 270, side: 440, insp: 0.36, sheetOff: false, inspOff: false, swap: false};
  var L = load();

  function load() {
    try { return Object.assign({}, DEF, JSON.parse(localStorage.getItem(KEY) || '{}')); }
    catch (e) { return Object.assign({}, DEF); }
  }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(L)); } catch (e) { /* приватный режим */ } }

  function apply() {
    var grid = document.querySelector('.game-layout');
    if (!grid) { return; }
    var sheet = L.sheetOff ? '0px' : L.sheet + 'px', side = L.side + 'px';
    grid.classList.toggle('layout-swap', !!L.swap);
    grid.classList.toggle('sheet-off', !!L.sheetOff);
    grid.style.setProperty('--sheet-w', sheet);
    grid.style.setProperty('--side-w', side);
    var sideEl = document.querySelector('.side');
    if (sideEl) {
      sideEl.classList.toggle('insp-off', !!L.inspOff);
      sideEl.style.setProperty('--insp-h', Math.round(L.insp * 100) + '%');
    }
    window.dispatchEvent(new Event('resize'));
  }

  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function startDrag(e, which) {
    if (window.innerWidth <= 980) { return; }
    e.preventDefault();
    var grid = document.querySelector('.game-layout'), rect = grid.getBoundingClientRect();
    var side = document.querySelector('.side'), srect = side.getBoundingClientRect();
    document.body.classList.add('dragging');
    function move(ev) {
      var x = ev.clientX, y = ev.clientY;
      if (which === 'inspector') {
        L.inspOff = false;
        L.insp = clamp((y - srect.top) / srect.height, 0.12, 0.8);
      } else {
        // какая колонка слева, зависит от обмена сторон
        var leftIsSheet = !L.swap;
        var fromLeft = clamp(x - rect.left, 0, rect.width), fromRight = clamp(rect.right - x, 0, rect.width);
        var isLeftGutter = (which === 'sheet') === leftIsSheet;
        var w = isLeftGutter ? fromLeft : fromRight;
        if (which === 'sheet') { L.sheetOff = w < 120; if (!L.sheetOff) { L.sheet = clamp(w, 200, 480); } }
        else { L.side = clamp(w, 300, Math.min(900, rect.width - 420)); }
      }
      apply();
    }
    function up() {
      document.removeEventListener('mousemove', move); document.removeEventListener('mouseup', up);
      document.body.classList.remove('dragging'); save();
    }
    document.addEventListener('mousemove', move); document.addEventListener('mouseup', up);
  }

  document.addEventListener('mousedown', function (e) {
    var g = e.target.closest('[data-gutter]');
    if (g) { startDrag(e, g.getAttribute('data-gutter')); }
  });
  document.addEventListener('dblclick', function (e) {
    var g = e.target.closest('[data-gutter]'); if (!g) { return; }
    var which = g.getAttribute('data-gutter');
    if (which === 'sheet') { L.sheetOff = !L.sheetOff; }
    else if (which === 'inspector') { L.inspOff = !L.inspOff; }
    else { L.side = L.side > 360 ? 340 : DEF.side; }
    apply(); save();
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-layout]');
    if (b) {
      var act = b.getAttribute('data-layout');
      if (act === 'sheet') { L.sheetOff = !L.sheetOff; }
      if (act === 'swap') { L.swap = !L.swap; }
      if (act === 'reset') { L = Object.assign({}, DEF); }
      apply(); save();
      var menu = b.closest('details'); if (menu) { menu.open = false; }
      return;
    }
  }, true);

  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', apply); } else { apply(); }
  window.DC = window.DC || {};
  window.DC.layout = {apply: apply, reset: function () { L = Object.assign({}, DEF); apply(); save(); }};
})();
