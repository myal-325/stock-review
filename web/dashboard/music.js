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
  /* 可横向切换的六个页面（头像页只能点头像进，不参与滑动） */
  var ORDER = ['home', 'article', 'projects', 'gallery', 'player', 'settings'];
  /* 视觉顺序（含头像页），只用来决定滑入滑出方向 */
  var VIS = ['home', 'about', 'article', 'projects', 'gallery', 'player', 'settings'];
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


  /* 首次进音乐页的一次性提示 */
  var NOTICE_KEY = 'plNoticeAck';
  function maybeNotice(){
    var n = document.getElementById('plNotice'); if (!n) return;
    var acked = false;
    try { acked = localStorage.getItem(NOTICE_KEY) === '1'; } catch(e){}
    n.hidden = !!acked;
  }
  (function(){
    var ok = document.getElementById('plNoticeOk');
    if (ok) ok.addEventListener('click', function(){
      try { localStorage.setItem(NOTICE_KEY, '1'); } catch(e){}
      var n = document.getElementById('plNotice'); if (n) n.hidden = true;
    });
  })();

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
    window.__view = next;
    syncTabs();
    document.title = next === 'player' ? ((window.__plTitle || '播放器') + ' · .myal') : 'yal · 首页';
    if (next === 'player') {
      if (window._plBoot) window._plBoot(); else setTimeout(function(){ (window._plBoot || function(){})(); }, 0);
      setTimeout(function(){ (window._plResync || function(){})(); }, 60);
      maybeNotice();
    }
    if (next === 'gallery') {
      if (window._galleryLoad) window._galleryLoad(); else setTimeout(function(){ (window._galleryLoad || function(){})(); }, 0);
    }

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
    var target = (h && views[h]) ? h : cur;
    Object.keys(views).forEach(function (k) {
      views[k].classList.remove('is-active', 'is-left');
    });
    views[target].classList.add('is-active');
    cur = target;
    window.__view = cur;
    syncTabs();
    if (cur === 'player') maybeNotice();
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


/* ===== 播放器：可视化（仿参考卡面） / 卡片（Apple Music） ===== */
(function(){
  var pl      = document.getElementById('pl');
  if (!pl) return;
  var audio   = new Audio();
  audio.preload = 'metadata';
  audio.crossOrigin = 'anonymous';

  var $ = function(id){ return document.getElementById(id); };
  var el = {
    bg:$('plBg'), style:$('plStyle'), imm:$('plImm'),
    /* 可视化 */
    vTitle:$('vTitle'), vArtist:$('vArtist'), vAlbum:$('vAlbum'), vTrack:$('vTrack'),
    vFrom:$('vizFrom'), cvNo:$('vizCvNo'), canvas:$('vCanvas'),
    vBar:$('vBar'), vFill:$('vFill'), vCur:$('vCur'), vDur:$('vDur'),
    vPrev:$('vPrev'), vPlay:$('vPlay'), vNext:$('vNext'),
    /* 卡片 */
    title:$('plTitle'), artist:$('plArtist'), meta:$('plMeta'),
    wave:$('plWave'), bar:$('plBar'), fill:$('plFill'), cur:$('plCur'), dur:$('plDur'),
    prev:$('plPrev'), play:$('plPlay'), next:$('plNext'),
    list:$('plList'), lyric:$('plLyricInner'),
    cover:$('plCover'), cover2:$('plCover2'), cardCv:$('plCardCv'), disc:$('plDisc'),
    ghost:$('vizGhost'), queue:$('vizQueue')
  };

  var tracks = [], idx = -1, actx = null, analyser = null, srcNode = null;
  var booted = false, vzStarted = false;
  var freq = null, levels = [], raf = 0, NB = 56;

  /* ---- 音量（可拖拽） ---- */
  var volEl = document.getElementById('plVol');
  var volFill = document.getElementById('plVolFill');
  var volDrag = false;
  var VOL_KEY = 'plVolume';
  var initVol = parseFloat(localStorage.getItem(VOL_KEY));
  if (!isFinite(initVol)) initVol = 0.8;
  audio.volume = Math.max(0, Math.min(1, initVol));

  function paintVol(){
    if (!volFill) return;
    volFill.style.width = (audio.volume * 100).toFixed(1) + '%';
  }
  function setVolFrom(ev){
    if (!volEl) return;
    var r = volEl.getBoundingClientRect();
    var x = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    var v = Math.max(0, Math.min(1, x / r.width));
    audio.volume = v;
    try { localStorage.setItem(VOL_KEY, String(v)); } catch(e){}
    paintVol();
  }
  if (volEl) {
    volEl.addEventListener('pointerdown', function(ev){
      volDrag = true;
      try { volEl.setPointerCapture(ev.pointerId); } catch(e){}
      setVolFrom(ev); ev.preventDefault();
    });
    volEl.addEventListener('pointermove', function(ev){ if (volDrag) setVolFrom(ev); });
    volEl.addEventListener('pointerup', function(){ volDrag = false; });
    volEl.addEventListener('pointercancel', function(){ volDrag = false; });
    volEl.addEventListener('wheel', function(ev){
      audio.volume = Math.max(0, Math.min(1, audio.volume + (ev.deltaY < 0 ? 0.05 : -0.05)));
      try { localStorage.setItem(VOL_KEY, String(audio.volume)); } catch(e){}
      paintVol(); ev.preventDefault();
    }, { passive: false });
    paintVol();
  }

  function fmt(s){
    if (!isFinite(s) || s < 0) s = 0;
    var m = Math.floor(s / 60), x = Math.floor(s % 60);
    return m + ':' + (x < 10 ? '0' : '') + x;
  }
  function pad2(n){ n = parseInt(n, 10) || 0; return (n < 10 ? '0' : '') + n; }

  function warmNext(){
    return; /* 预取会与当前曲争带宽，已停用 */
  }
  function warmNextOld(){
    if (tracks.length < 2 || !tracks.length) return;
    var t = tracks[(idx + 1) % tracks.length];
    if (!t || !t.src) return;
    try { if (warm) { warm.src = ''; warm = null; } } catch(e){}
    warm = new Audio();
    warm.preload = 'auto';
    warm.src = t.src;
    try { warm.load(); } catch(e){}
  }

  function ensureAudio(){
    if (actx) { if (actx.state === 'suspended') actx.resume(); return; }
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try {
      actx = new AC();
      srcNode = actx.createMediaElementSource(audio);
      analyser = actx.createAnalyser();
      analyser.fftSize = 2048;
      analyser.smoothingTimeConstant = 0.78;
      srcNode.connect(analyser);
      analyser.connect(actx.destination);
      freq = new Uint8Array(analyser.frequencyBinCount);
      levels = new Array(NB); for (var i = 0; i < NB; i++) levels[i] = 0;
    } catch(e){ actx = null; }
  }

  var lyricLines = [], lyricIdx = -1, lyricWrap = null;
  function renderLyrics(t){
    lyricWrap = document.getElementById('plLyric');
    var lines = (t && t.lyric && t.lyric.length) ? t.lyric : null;
    if (!lines){
      lyricLines = []; lyricIdx = -1;
      if (el.lyric) el.lyric.innerHTML = '<div class="ly ly-empty">暂无歌词</div>';
      return;
    }
    lyricLines = lines.slice().sort(function(a,b){ return a.t - b.t; });
    lyricIdx = -1;
    if (el.lyric){
      el.lyric.innerHTML = lyricLines.map(function(l){
        return '<div class="ly" data-t="' + l.t + '">' + (l.text || '') +
          (l.tr ? '<span class="ly-tr">' + l.tr + '</span>' : '') + '</div>';
      }).join('');
      el.lyric.style.transform = 'translateY(0px)';
      lyricIdx = -2;
      syncLyric(-1);
      if (window.requestAnimationFrame) requestAnimationFrame(resyncLyric);
    }
  }
  function syncLyric(c){
    if (!el.lyric || !lyricLines.length || !lyricWrap) return;
    var i = -1;
    for (var k = 0; k < lyricLines.length; k++){ if (lyricLines[k].t <= c + 0.12) i = k; else break; }
    if (i === lyricIdx) return;
    lyricIdx = i;
    var nodes = el.lyric.children;
    for (var n = 0; n < nodes.length; n++){
      if (nodes[n].classList) nodes[n].classList.toggle('is-on', n === i);
    }
    /* 开头还没到第一句时，也把第一句摆到跟唱位置，避免"从顶上开始、到点才跳" */
    var act = nodes[i >= 0 ? i : 0];
    if (act){
      var h = lyricWrap.clientHeight || 0;
      var target = h * 0.42 - (act.offsetTop + act.offsetHeight / 2);
      el.lyric.style.transform = 'translateY(' + Math.round(target) + 'px)';
    }
  }

  function resyncLyric(){
    lyricIdx = -2;
    try { syncLyric((audio && audio.currentTime) || 0); } catch(e){}
  }

  function paint(t){
    var cover = (t && (t.cover || '')) || 'assets/home/bg-glass.jpg';
    if (cover){
      pl.style.setProperty('--pl-cover', 'url("' + cover + '")');
      if (el.cover)  el.cover.style.backgroundImage  = 'url("' + cover + '")';
      if (el.cover2) el.cover2.style.backgroundImage = 'url("' + cover + '")';
      if (el.cardCv) el.cardCv.style.backgroundImage = 'url("' + cover + '")';
      document.body.style.setProperty('--imm-cover', cover ? 'url("' + cover + '")' : '');
    }
    var title = t ? (t.title || '未命名') : '暂无音乐';
    var artist = t ? (t.artist || '') : '把你的歌放进 music.json';
    var album = t ? (t.album || '—') : '—';
    var year = t ? (t.year || '') : '';
    var sub = [artist, year].filter(Boolean).join(' · ') || '—';

    if (el.vTitle)  el.vTitle.textContent  = title;
    if (el.vArtist) el.vArtist.textContent = artist || '—';
    if (el.vAlbum)  el.vAlbum.textContent  = album;
    if (el.vTrack)  el.vTrack.textContent  = tracks.length ? pad2(idx + 1) : '00';
    if (el.vFrom)   el.vFrom.textContent   = tracks.length ? pad2(tracks.length) : '00';
    if (el.cvNo)    el.cvNo.textContent    = tracks.length ? pad2(tracks.length) : '00';
    if (el.ghost)   el.ghost.textContent   = title.toUpperCase();
    if (el.title)   el.title.textContent   = title;
    if (el.artist)  el.artist.textContent  = artist || '—';
    if (el.meta)    el.meta.textContent    = [album, year, tracks.length ? 'TRACK ' + pad2(idx + 1) : ''].filter(Boolean).join(' · ') || '—';
    renderLyrics(t);
    paintQueue();
    window.__plTitle = title;
    document.title = (window.__view === 'player') ? (title + ' · .myal') : 'yal · 首页';
  }

  function paintQueue(){
    var box = el.queue; if (!box) return;
    var n = 5, html = '', def = 'assets/home/bg-glass.jpg';
    for (var i = 0; i < n; i++){
      var t = tracks.length ? tracks[(idx + 1 + i) % tracks.length] : null;
      var src = (t && t.cover) || def;
      html += '<div class="vq" style="background-image:url(\'' + src + '\')"></div>';
    }
    box.innerHTML = html;
  }

  function syncTime(){
    var d = audio.duration || 0, c = audio.currentTime || 0, p = d ? (c / d * 100) : 0;
    if (el.vFill) el.vFill.style.width = p + '%';
    if (el.fill)  el.fill.style.width  = p + '%';
    if (el.vCur)  el.vCur.textContent  = fmt(c);
    if (el.vDur)  el.vDur.textContent  = fmt(d);
    if (el.cur)   el.cur.textContent   = fmt(c);
    if (el.dur)   el.dur.textContent   = (el.dur.classList && el.dur.classList.contains('pl-remain')) ? '-' + fmt(Math.max(0, d - c)) : fmt(d);
    syncLyric(c);
  }

  function isPlaying(){ return !audio.paused && !audio.ended && audio.readyState > 2; }
  function setPlayIcon(){
    var on = !audio.paused;
    pl.classList.toggle('is-playing', on);
    var ico = on
      ? '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><rect x="7" y="5" width="3.6" height="14" rx="1"/><rect x="13.4" y="5" width="3.6" height="14" rx="1"/></svg>'
      : '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M8 5.2v13.6L19 12z"/></svg>';
    [el.play, el.vPlay].forEach(function(b){ if (b) b.innerHTML = ico; });
  }

  function renderList(){
    if (!el.list) return;
    if (!tracks.length){
      el.list.innerHTML = '<li class="is-empty" style="pointer-events:none;opacity:.55">还没有歌 · 把音乐放进 music.json</li>';
      return;
    }
    el.list.innerHTML = tracks.map(function(t, i){
      return '<li data-i="' + i + '" class="' + (i === idx ? 'is-on' : '') + '">' +
        '<span class="li-n">' + pad2(i + 1) + '</span>' +
        '<span class="li-t">' + (t.title || '未命名') + '</span>' +
        '<span class="li-a">' + (t.artist || '') + '</span>' +
        '<span class="li-s">' + (t.source || 'local') + '</span></li>';
    }).join('');
  }

  function load(i, autoplay){
    if (!tracks.length) { paint(null); return; }
    var ni = (i + tracks.length) % tracks.length;
    var t = tracks[ni];
    var same = (ni === idx) && !!audio.src && !audio.ended;   /* 同一首不重置，避免"一进去就回到开头" */
    if (!same){
      idx = ni;
      audio.src = t.src || '';
      try { audio.load(); } catch(e){}
    }
    paint(t); renderList(); syncTime();
    if (autoplay){ ensureAudio(); audio.play().catch(function(){}); }
  }
  function toggle(){
    if (!tracks.length) return;
    ensureAudio();
    if (audio.paused) audio.play().catch(function(){}); else audio.pause();
  }
  /* ---- 频谱：波形条 + 卡片波形 ---- */
  function tick(){
    raf = requestAnimationFrame(tick);
    if (document.hidden) return;
    if (window.__view !== 'player') return;
    var playing = !audio.paused && !audio.ended;
    var data = null;
    if (analyser && playing){
      analyser.getByteFrequencyData(freq);
      for (var k = 0; k < NB; k++){
        var lo = Math.floor(Math.pow(k / NB, 1.8) * freq.length * 0.72);
        var hi = Math.max(lo + 1, Math.floor(Math.pow((k + 1) / NB, 1.8) * freq.length * 0.72));
        var s = 0; for (var q = lo; q < hi; q++) s += freq[q];
        var v = Math.min(1, (s / (hi - lo)) / 200);
        levels[k] = levels[k] * 0.55 + v * 0.45;
      }
    } else {
      for (var k2 = 0; k2 < NB; k2++) levels[k2] *= 0.86;
    }
    if (el.wave){
      if (!el.wave.children.length){
        var buf = '';
        for (var b = 0; b < NB; b++) buf += '<i style="height:2px"></i>';
        el.wave.innerHTML = buf;
      }
      for (var c = 0; c < NB; c++){
        var bar = el.wave.children[c];
        if (bar) bar.style.height = Math.max(2, levels[c] * 26) + 'px';
      }
    }
    drawViz();
  }

  function drawViz(){
    var cv = el.canvas;
    if (!cv || pl.dataset.style !== 'viz') return;
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var w = cv.clientWidth || 600, h = cv.clientHeight || 26;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)){
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    }
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    var n = Math.max(60, Math.min(220, Math.round(w / 3.2)));
    var mid = h / 2;
    for (var i = 0; i < n; i++){
      var lp = Math.pow(Math.sin(Math.PI * (i + 0.5) / n), 0.55);
      var k = Math.min(NB - 1, Math.floor(i / n * NB));
      var v = (levels[k] || 0) * 0.9 + 0.10;
      var bh = Math.max(1, lp * v * (h - 2));
      var x = i * (w / n) + 0.5;
      ctx.fillStyle = i / n < 0.62 ? 'rgba(27,27,27,.72)' : 'rgba(197,33,58,.82)';
      ctx.fillRect(x, mid - bh / 2, Math.max(1, w / n * 0.42), bh);
    }
  }

  /* ---- 风格切换（渲染 + 按钮状态保持一致） ---- */
  function applyStyle(st){
    st = (st === 'amll') ? 'amll' : 'viz';
    pl.dataset.style = st;
    if (el.style) {
      [].forEach.call(el.style.querySelectorAll('button[data-style]'), function(x){
        var on = x.dataset.style === st;
        x.classList.toggle('is-on', on);
        x.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    }
    return st;
  }

  /* ---- 数据（懒加载：首次进入播放器才启动） ---- */
  function bootPlayer(){
    if (booted) return;
    booted = true;
    var api = window.musicLocal && window.musicLocal.tracks;
    var ready = api ? Promise.resolve({tracks: api}) : fetch('/music.json', {cache:'no-store'}).then(function(r){ return r.json(); });
    ready.then(function(d){
      tracks = (d && d.tracks) || [];
      var st = localStorage.getItem('plStyle');
      applyStyle(st === 'amll' ? 'amll' : 'viz');
      if (tracks.length){ if (!audio.src) load(0, false); else { paint(tracks[idx] || tracks[0]); renderList(); } }
      else { paint(null); renderList(); }
      syncTime(); tick(); startVz();
    }).catch(function(){ paint(null); renderList(); tick(); startVz(); });
  }

  /* ---- 事件 ---- */
  [el.play, el.vPlay].forEach(function(b){ if (b) b.addEventListener('click', toggle); });
  [el.prev, el.vPrev].forEach(function(b){ if (b) b.addEventListener('click', function(){ load(idx - 1, true); }); });
  [el.next, el.vNext].forEach(function(b){ if (b) b.addEventListener('click', function(){ load(idx + 1, true); }); });
  if (el.list) el.list.addEventListener('click', function(e){
    var li = e.target.closest('li'); if (!li || !li.dataset.i) return;
    load(parseInt(li.dataset.i, 10), true);
  });
  audio.addEventListener('timeupdate', syncTime);
  audio.addEventListener('loadedmetadata', syncTime);
  audio.addEventListener('play', function(){ ensureAudio(); setPlayIcon(); var ct = tracks[idx]; if (ct) vzPeaksDecode(ct); });
  audio.addEventListener('waiting', function(){ pl.classList.add('is-loading'); });
  ['playing','canplay','pause'].forEach(function(ev){
    audio.addEventListener(ev, function(){ pl.classList.remove('is-loading'); });
  });
  audio.addEventListener('pause', setPlayIcon);
  audio.addEventListener('ended', function(){ load(idx + 1, true); });

  if (el.style) el.style.addEventListener('click', function(e){
    var b = e.target.closest('button[data-style]'); if (!b) return;
    applyStyle(b.dataset.style);
    localStorage.setItem('plStyle', b.dataset.style);
    setTimeout(function(){ drawViz(); resyncLyric(); }, 60);
  });

  function setImm(on){
    document.body.classList.toggle('immersive', on);
    document.documentElement.style.overflow = on ? 'hidden' : '';
    if (on) ensureAudio();
  }
  if (el.imm) el.imm.addEventListener('click', function(){ setImm(!document.body.classList.contains('immersive')); });
  window.addEventListener('keydown', function(e){
    var imm = document.body.classList.contains('immersive');
    if (e.key === 'Escape' || (imm && (e.key === 'i' || e.key === 'I'))){ if (imm) setImm(false); return; }
    if (imm && (e.key === 'ArrowLeft')){ load(idx - 1, true); return; }
    if (imm && (e.key === 'ArrowRight')){ load(idx + 1, true); return; }
    if (imm && e.code === 'Space'){ e.preventDefault(); toggle(); }
  }, true);

  window.addEventListener('resize', function(){ resyncLyric(); });
  window._plResync = resyncLyric;
  window._pl = { load: load, toggle: toggle, tracks: function(){ return tracks; }, state: function(){ return { idx: idx, style: pl.dataset.style, playing: !audio.paused }; } };
  window._plBoot = bootPlayer;
  if (document.querySelector('.view[data-view="player"].is-active')) bootPlayer();

  /* ================= 可视化：音频分析纸 ================= */
  var vz = {
    root: document.getElementById('vz'),
    from: document.getElementById('vzFrom'),
    no: document.getElementById('vzNo'),
    album: document.getElementById('vzAlbum'),
    quality: document.getElementById('vzQuality'),
    bpm: document.getElementById('vzBpm'),
    bpmFill: document.getElementById('vzBpmFill'),
    genre: document.getElementById('vzGenre'),
    durBig: document.getElementById('vzDurBig'),
    spec: document.getElementById('vzSpec'),
    wave: document.getElementById('vzWave'),
    head: document.getElementById('vzHead'),
    tech: document.getElementById('vzTech'),
    lyric: document.getElementById('vzLyric'),
    ly: document.querySelector('#vzLyric .vz-ly'),
    lytr: document.querySelector('#vzLyric .vz-lytr'),
    color: document.getElementById('vzColor')
  };
  var vzPeaks = {};        /* src -> Float32Array */
  var vzLyricKey = '';
  var VZ_BG_KEY = 'plVizBg';

  function clockStr(sec){
    sec = Math.max(0, Math.round(sec || 0));
    var m = Math.floor(sec / 60), s2 = sec % 60;
    return m + ':' + (s2 < 10 ? '0' : '') + s2;
  }
  function lum(hex){
    var c = hex.replace('#','');
    if (c.length === 3) c = c[0]+c[0]+c[1]+c[1]+c[2]+c[2];
    var r = parseInt(c.substr(0,2),16)/255, g = parseInt(c.substr(2,2),16)/255, b = parseInt(c.substr(4,2),16)/255;
    return 0.2126*r + 0.7152*g + 0.0722*b;
  }
  function applyVzBg(hex, save){
    if (!hex) return;
    pl.style.setProperty('--vz-bg', hex);
    var pal = vz.color && vz.color.closest('.vz-pal');
    if (pal) pal.style.setProperty('--pal', hex);
    var dark = lum(hex) < 0.45;
    pl.classList.toggle('vz-dark', dark);
    if (vz.color && vz.color.value.toLowerCase() !== hex.toLowerCase()) vz.color.value = hex;
    if (save){ try { localStorage.setItem(VZ_BG_KEY, hex); } catch(e){} }
  }

  function vzSetTrack(t){
    if (!vz.from) return;
    var album = (t && t.album) || '—';
    vz.from.textContent = album;
    vz.album.textContent = album;
    vz.no.textContent = tracks.length ? pad2(idx + 1) : '00';
    vz.quality.textContent = (t && t.quality) || '—';
    var bpm = t && t.bpm;
    vz.bpm.textContent = bpm ? Number(bpm).toFixed(2) : '—';
    if (vz.bpmFill){
      vz.bpmFill.style.width = '5px';
      vz.bpmFill.style.animationDuration = bpm ? (60 / Number(bpm) * 6).toFixed(2) + 's' : '2.8s';
    }
    vz.genre.textContent = (t && t.genre) || '—';
    vz.durBig.textContent = t && t.dur ? clockStr(t.dur) : '0:00';
    var tech = t ? [
      ['Dynamic range', (t.lra != null ? Number(t.lra).toFixed(1) : '—') + (t.lra != null ? ' dB' : '')],
      ['Loudness*', (t.lufs != null ? Number(t.lufs).toFixed(1) : '—') + (t.lufs != null ? ' dB' : '')],
      ['Sample rate', t.sr ? Number(t.sr).toFixed(1) + ' kHz' : '—'],
      ['Bit depth', '—'],
      ['Channels', t.ch || '—'],
      ['Bitrate', t.br ? t.br + ' kbps' : '—'],
      ['File size', t.size ? Number(t.size).toFixed(1) + ' MB' : '—'],
      ['Format', t.fmt || '—']
    ] : [];
    if (vz.tech){
      vz.tech.innerHTML = tech.map(function(kv){
        return '<div><span>' + kv[0] + '</span><b>' + kv[1] + '</b></div>';
      }).join('');
    }
    if (!audio.paused) vzPeaksDecode(t);
  }

  /* 整轨波形：一次解码算峰值，缓存 */
  function vzPeaksDecode(t){
    if (!t || !t.src) return;
    var key = t.src;
    if (vzPeaks[key]) return;
    vzPeaks[key] = 'loading';
    fetch(t.src).then(function(r){ return r.arrayBuffer(); }).then(function(buf){
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) { vzPeaks[key] = null; return; }
      var ac = new AC();
      return ac.decodeAudioData(buf).then(function(ab){
        var ch = ab.getChannelData(0), n = 1400, step = Math.floor(ch.length / n) || 1;
        var out = new Float32Array(n), pk = 0;
        for (var c = 0; c < n; c++){
          var s0 = c * step, e0 = Math.min(ch.length, s0 + step), mx = 0;
          for (var q = s0; q < e0; q += 3){ var v = Math.abs(ch[q]); if (v > mx) mx = v; }
          out[c] = mx; if (mx > pk) pk = mx;
        }
        if (pk > 0) for (var k = 0; k < n; k++) out[k] = out[k] / pk;
        vzPeaks[key] = out;
        try { ac.close(); } catch(e){}
      });
    }).catch(function(){ vzPeaks[key] = null; });
  }

  function vzDrawSpec(){
    var cv = vz.spec; if (!cv) return;
    var F = freq || new Uint8Array(1024);
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var w = cv.clientWidth, h = cv.clientHeight;
    if (!w || !h) return;
    if (cv.width !== Math.round(w*dpr) || cv.height !== Math.round(h*dpr)){ cv.width = Math.round(w*dpr); cv.height = Math.round(h*dpr); }
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,w,h);
    var padL = 34, padR = 8, padB = 18, padT = 6;
    var plotW = w - padL - padR, plotH = h - padB - padT;
    var ink = getComputedStyle(pl).getPropertyValue('--vz-ink').trim() || '#1c2b4a';
    var line = getComputedStyle(pl).getPropertyValue('--vz-line').trim() || 'rgba(28,43,74,.2)';
    ctx.strokeStyle = line; ctx.fillStyle = line;
    ctx.lineWidth = 1; ctx.font = '9px ui-monospace, monospace';
    /* dB 网格 */
    for (var db = 0; db >= -100; db -= 20){
      var y = padT + plotH * (-db / 100);
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
      ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(String(db), padL - 6, y);
    }
    /* 频率刻度 */
    var ticks = [[20,'20'],[200,'200'],[1000,'1K'],[2000,'2K'],[5000,'5K'],[10000,'10K'],[20000,'20K']];
    var fmin = 20, fmax = 20000;
    ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    ticks.forEach(function(tk){
      var x = padL + plotW * (Math.log(tk[0]/fmin) / Math.log(fmax/fmin));
      ctx.fillText(tk[1], x, h - padB + 5);
    });
    /* 柱：按对数频率取 analyser 能量 */
    var N = Math.max(48, Math.min(140, Math.round(plotW / 6)));
    var barW = plotW / N;
    for (var i = 0; i < N; i++){
      var f0 = fmin * Math.pow(fmax/fmin, i / N);
      var f1 = fmin * Math.pow(fmax/fmin, (i+1) / N);
      var b0 = Math.floor(f0 / 22050 * (F.length - 1));
      var b1 = Math.max(b0 + 1, Math.floor(f1 / 22050 * (F.length - 1)));
      var sum = 0, cnt = 0;
      for (var b = b0; b < b1 && b < F.length; b++){ sum += F[b]; cnt++; }
      var v = cnt ? (sum / cnt) / 255 : 0;
      if (levels[i % NB]) v = Math.max(v, levels[i % NB] * 0.9);
      v = Math.max(v, 0.015);
      var bh = Math.max(1, v * plotH);
      ctx.fillStyle = ink; ctx.globalAlpha = .82;
      ctx.fillRect(padL + i*barW + barW*0.15, padT + plotH - bh, Math.max(1, barW*0.62), bh);
    }
    ctx.globalAlpha = 1;
  }

  function vzDrawWave(){
    var cv = vz.wave; if (!cv) return;
    var t = tracks[idx]; if (!t) return;
    var peaks = vzPeaks[t.src];
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var w = cv.clientWidth, h = cv.clientHeight;
    if (!w || !h) return;
    if (cv.width !== Math.round(w*dpr) || cv.height !== Math.round(h*dpr)){ cv.width = Math.round(w*dpr); cv.height = Math.round(h*dpr); }
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,w,h);
    var ink = getComputedStyle(pl).getPropertyValue('--vz-ink').trim() || '#1c2b4a';
    var line = getComputedStyle(pl).getPropertyValue('--vz-line').trim() || 'rgba(28,43,74,.2)';
    var mid = h/2;
    ctx.strokeStyle = line; ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(w, mid); ctx.stroke();
    if (!peaks || typeof peaks === 'string') return;
    var n = peaks.length, bw = w / n;
    ctx.fillStyle = ink;
    for (var i = 0; i < n; i++){
      var bh = Math.max(0.6, peaks[i] * (h*0.46));
      ctx.fillRect(i*bw, mid - bh, Math.max(0.6, bw*0.7), bh*2);
    }
  }

  function startVz(){
    if (vzStarted) return;
    vzStarted = true;
    requestAnimationFrame(vzFrame);
  }
  function vzFrame(){
    requestAnimationFrame(vzFrame);
    if (document.hidden) return;
    if (window.__view !== 'player') return;
    if (pl.dataset.style !== 'viz') return;
    vzDrawSpec(); vzDrawWave();
    /* 播放头 + 时间 */
    var t = tracks[idx] || null;
    var d = (t && t.dur) || (audio && audio.duration) || 0;
    var c = (audio && audio.currentTime) || 0;
    if (vz.head && d > 0) vz.head.style.left = Math.min(100, c/d*100) + '%';
    if (el.vCur) el.vCur.textContent = clockStr(c);
    if (el.vDur) el.vDur.textContent = clockStr(d);
    if (document.getElementById('vzMid')) document.getElementById('vzMid').textContent = d ? clockStr(d*0.5) : '—';
    /* 歌词卡 */
    if (t && t.lyric && t.lyric.length){
      var line = null, k = (t.src || '') + ':' + idx;
      for (var i = 0; i < t.lyric.length; i++) if (t.lyric[i].t <= c + 0.12) line = t.lyric[i];
      if (!line) line = t.lyric[0];
      var key = k + '|' + (line ? line.text : '');
      if (key !== vzLyricKey){
        vzLyricKey = key;
        if (vz.ly) vz.ly.textContent = line ? line.text : '';
        if (vz.lytr) vz.lytr.textContent = (line && line.tr) || '';
        if (vz.lyric){
          vz.lyric.classList.toggle('is-empty', !line);
          if (line){
            if (vz.lyric){
              vz.lyric.classList.remove('pop');
              void vz.lyric.offsetWidth;
              vz.lyric.classList.add('pop');
            }
          }
        }
      }
    } else if (vz.lyric && !vz.lyric.classList.contains('is-empty')){
      vz.lyric.classList.add('is-empty'); vzLyricKey = '';
    }
  }

  if (vz.color){
    var saved = '';
    try { saved = localStorage.getItem(VZ_BG_KEY) || ''; } catch(e){}
    if (saved) applyVzBg(saved, false);
    vz.color.addEventListener('input', function(){ applyVzBg(this.value, true); });
  }
  var _paint0 = paint;
  paint = function(t){ _paint0(t); vzSetTrack(t); };

})();

/* ===== 图片页：父页面整页黑底灯箱（滚动条在外层、背景不动） ===== */
(function(){
  const gv=document.getElementById('gv'), gvImg=document.getElementById('gvImg'),
        gvCap=document.getElementById('gvCap'), gvClose=document.getElementById('gvClose');
  if(!gv||!gvImg) return;
  const PG='https://myal-325.github.io/pic-go/';
  const JD='https://cdn.jsdelivr.net/gh/myal-325/pic-go@main/';
  const RAW='https://raw.githubusercontent.com/myal-325/pic-go/main/';
  let cur=null;
  const enc=p=>p.split('/').map(encodeURIComponent).join('/');
  const abs=(base,p)=>base+enc(p);

  function setSrc(el, list, i){
    i=i||0; if(i>=list.length) return;
    el.onerror=()=>setSrc(el,list,i+1);
    el.src=list[i];
  }
  function open(it){
    cur=it;
    const t=it.thumb||it.path;
    gvCap.textContent=it.name+(it.size?' · '+(it.size/1048576).toFixed(1)+' MB':'');
    document.documentElement.classList.add('gv-open');
    gv.hidden=false; gv.scrollTop=0;
    setSrc(gvImg,[abs(PG,t),abs(JD,t),abs(RAW,t)]);
    const full=new Image();
    full.onload=()=>{ if(cur===it) setSrc(gvImg,[full.src]); };
    setSrc(full,[abs(PG,it.path),abs(JD,it.path),abs(RAW,it.path)]);
    try{ history.pushState({gv:1},'','#photo'); }catch(e){}
    try{ window.focus(); }catch(e){}
  }
  function close(){
    cur=null; gv.hidden=true; gvImg.removeAttribute('src');
    document.documentElement.classList.remove('gv-open');
  }
  gvClose.addEventListener('click',close);
  gv.addEventListener('click',e=>{ if(e.target===gv||e.target.classList.contains('gv-inner')) close(); });
  document.addEventListener('keydown',e=>{ if(e.key==='Escape'&&!gv.hidden) close(); });
  window.addEventListener('popstate',()=>{ if(!gv.hidden) close(); });
  const frame=document.getElementById('gframe');
  const galleryView=document.querySelector('.view[data-view="gallery"]');
  /* 图集 iframe 懒加载：第一次打开图片视图才请求 pic-go */
  function ensureGallery(){
    if (!frame) return;
    if (!frame.getAttribute('src')){
      const src = frame.getAttribute('data-src');
      if (src) frame.src = src;
    }
  }
  window._galleryLoad = ensureGallery;
  if (galleryView && galleryView.classList.contains('is-active')) ensureGallery();
  window.addEventListener('message',e=>{
    const d=e.data||{};
    if(d.type==='picgo:open'&&d.path) open(d);
    if(d.type==='picgo:close') close();
    if(d.type==='picgo:h'&&frame&&d.h){
      const h=Math.min(Math.max(d.h,600),30000);
      frame.style.height=h+'px';
      if(galleryView) galleryView.scrollTop=galleryView.scrollTop; // 保持位置
    }
    if(d.type==='picgo:scroll'&&galleryView&&typeof d.dy==='number'){
      galleryView.scrollTop += d.dy;
    }
  });
})();
