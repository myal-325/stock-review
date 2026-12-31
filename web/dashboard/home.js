/* 首页交互：逐字打字机（无上浮）+ 视图切换 + 每次换页模糊脉冲 + hash 路由 */
(function () {
  'use strict';

  /* ================= 打字机：逐字出现，不做上浮淡入 ================= */
  var TEXT = '欢迎来到.myal的个人页面 ☕';
  var box = document.getElementById('tw');
  var TYPE = 190, TYPE_JITTER = 40, HOLD = 2200, ERASE = 90, GAP = 700;

  if (box) {
    var i = 0, dir = 1;
    (function tick() {
      var wait;
      if (dir === 1) {
        if (i < TEXT.length) {
          i++; box.textContent = TEXT.slice(0, i);
          wait = TYPE + Math.random() * TYPE_JITTER;
        }
        else { dir = -1; wait = HOLD; }
      } else {
        if (i > 0) {
          i--; box.textContent = TEXT.slice(0, i);
          wait = ERASE;
        }
        else { dir = 1; wait = GAP; }
      }
      setTimeout(tick, wait);
    })();
  }

  /* ================= 模糊脉冲 ================= */

  /* ================= 视图切换 ================= */
  /* 可横向切换的四个页面（头像页只能点头像进，不参与滑动） */
  var ORDER = ['home', 'article', 'gallery', 'projects', 'settings'];
  /* 视觉顺序（含头像页），只用来决定滑入滑出方向 */
  var VIS = ['home', 'about', 'article', 'gallery', 'projects', 'settings'];
  var views = {};
  Array.prototype.forEach.call(document.querySelectorAll('.view'), function (v) {
    views[v.getAttribute('data-view')] = v;
  });

  var tabs = document.querySelectorAll('[data-go]');
  var cur = 'home';

  /* 卡片数量决定手机端列数：>2 张走双列 */
  var cardsBox = document.querySelector('.cards');
  if (cardsBox && cardsBox.children.length > 2) { cardsBox.classList.add('many'); }

  function syncTabs() {
    Array.prototype.forEach.call(tabs, function (t) {
      var on = t.getAttribute('data-go') === cur;
      t.classList.toggle('is-on', on);
      if (on) { t.setAttribute('aria-current', 'page'); }
      else { t.removeAttribute('aria-current'); }
    });
  }

  function go(next, silent) {
    if (!views[next] || next === cur) return;
    var from = views[cur], to = views[next];
    var forward = VIS.indexOf(next) > VIS.indexOf(cur);


    from.classList.remove('is-active');
    if (forward) { from.classList.add('is-left'); }
    else { from.classList.remove('is-left'); }

    to.classList.remove('is-left');
    to.classList.add('is-active');

    cur = next;
    syncTabs();

    if (!silent) {
      var h = next === 'home' ? '' : '#' + next;
      if (location.hash !== h) { history.replaceState(null, '', location.pathname + h); }
    }
  }

  Array.prototype.forEach.call(tabs, function (t) {
    t.addEventListener('click', function () { go(t.getAttribute('data-go')); });
  });

  (function init() {
    var h = (location.hash || '').replace('#', '');
    if (h && views[h] && h !== 'home') {
      views.home.classList.remove('is-active');
      views[h].classList.add('is-active');
      cur = h;
    }
    syncTabs();
  })();

  window.addEventListener('hashchange', function () {
    var h = (location.hash || '').replace('#', '') || 'home';
    go(h, true);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    if (cur === 'about') { go(e.key === 'ArrowRight' ? 'article' : 'home'); return; }
    var idx = ORDER.indexOf(cur) + (e.key === 'ArrowRight' ? 1 : -1);
    if (idx >= 0 && idx < ORDER.length) go(ORDER[idx]);
  });

  var x0 = null, y0 = null;
  document.addEventListener('touchstart', function (e) {
    if (e.touches.length !== 1) return;
    /* 头像只接受点击，从它起点的手势不参与横滑；底栏与卡片同理 */
    var t = e.target;
    if (t.closest && (t.closest('.who') || t.closest('.nav') || t.closest('.card'))) { x0 = null; return; }
    x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
  }, { passive: true });

  document.addEventListener('touchend', function (e) {
    if (x0 === null) return;
    var t = e.changedTouches[0];
    var dx = t.clientX - x0, dy = t.clientY - y0;
    x0 = null;
    if (Math.abs(dx) < 46 || Math.abs(dx) < Math.abs(dy) * 1.4) return;
    if (cur === 'about') { go(dx < 0 ? 'article' : 'home'); return; }
    var idx = ORDER.indexOf(cur) + (dx < 0 ? 1 : -1);
    if (idx >= 0 && idx < ORDER.length) go(ORDER[idx]);
  }, { passive: true });
})();
