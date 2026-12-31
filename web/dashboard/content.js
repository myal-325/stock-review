/* 前台内容渲染：文章列表 + 图集（数据来自 /api/content） */
(function () {
  'use strict';
  var artBox = document.getElementById('artList');
  var galBox = document.getElementById('galGrid');
  if (!artBox && !galBox) return;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c];
    });
  }

  /* 轻量正文渲染：空行分段、图片、链接 */
  function renderBody(text) {
    return String(text || '').split(/\n\s*\n/).map(function (para) {
      var s = esc(para.trim());
      if (!s) return '';
      s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, function (_, alt, url) {
        return '<img class="art-img" src="' + url + '" alt="' + alt + '" loading="lazy">';
      });
      s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
      s = s.replace(/\n/g, '<br>');
      return '<p>' + s + '</p>';
    }).join('');
  }

  function plain(text) {
    return String(text || '')
      .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
      .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function renderArticles(list) {
    if (!artBox) return;
    if (!list.length) {
      artBox.innerHTML = '<p class="art-empty">还没有文章。</p>';
      return;
    }
    artBox.innerHTML = list.map(function (a, i) {
      var tags = (a.tags || []).map(function (t) { return '<span class="art-tag">' + esc(t) + '</span>'; }).join('');
      var cover = a.cover ? '<img class="art-cover" src="' + esc(a.cover) + '" alt="" loading="lazy">' : '';
      var brief = plain(a.body).slice(0, 90);
      return '<article class="art" data-i="' + i + '">'
        + cover
        + '<div class="art-hd"><span class="art-date">' + esc(a.date || '') + '</span>' + tags + '</div>'
        + '<h3 class="art-tt">' + esc(a.title || '(无标题)') + '</h3>'
        + '<p class="art-brief">' + esc(brief) + (brief.length >= 90 ? '…' : '') + '</p>'
        + '<div class="art-body hide">' + renderBody(a.body) + '</div>'
        + '</article>';
    }).join('');
    artBox.addEventListener('click', function (e) {
      var card = e.target.closest('.art');
      if (!card) return;
      card.classList.toggle('open');
      var body = card.querySelector('.art-body');
      if (body) body.classList.toggle('hide');
    });
  }

  function openViewer(src) {
    var v = document.getElementById('cv');
    if (!v) {
      v = document.createElement('div');
      v.id = 'cv';
      v.className = 'cv';
      v.innerHTML = '<img alt=""><button class="cv-x" aria-label="关闭">×</button>';
      document.body.appendChild(v);
      v.addEventListener('click', function (e) {
        if (e.target === v || e.target.classList.contains('cv-x')) v.classList.remove('on');
      });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') v.classList.remove('on'); });
    }
    v.querySelector('img').src = src;
    v.classList.add('on');
  }

  function renderGallery(images) {
    if (!galBox) return;
    if (!images.length) {
      galBox.innerHTML = '<p class="art-empty">还没有图片。</p>';
      return;
    }
    galBox.innerHTML = images.map(function (u) {
      return '<button class="gal-i" type="button" data-src="' + esc(u) + '"><img src="' + esc(u) + '" alt="" loading="lazy"></button>';
    }).join('');
    galBox.addEventListener('click', function (e) {
      var b = e.target.closest('.gal-i');
      if (b) openViewer(b.getAttribute('data-src'));
    });
  }

  fetch('/api/content', { cache: 'no-store' })
    .then(function (r) { return r.ok ? r.json() : { articles: [], images: [] }; })
    .then(function (d) {
      renderArticles(d.articles || []);
      renderGallery(d.images || []);
    })
    .catch(function () {
      if (artBox) artBox.innerHTML = '<p class="art-empty">内容加载失败，稍后再试。</p>';
      if (galBox) galBox.innerHTML = '';
    });
})();
