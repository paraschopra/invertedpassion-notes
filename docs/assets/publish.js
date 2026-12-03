/* Behaviour for the static replica of notes.invertedpassion.com (Obsidian Publish look-alike). */
(function () {
  'use strict';
  var body = document.body;
  var container = document.querySelector('.published-container');
  var store = {
    get: function (k, s) { try { return (s || localStorage).getItem(k); } catch (e) { return null; } },
    set: function (k, v, s) { try { (s || localStorage).setItem(k, v); } catch (e) { /* storage unavailable */ } }
  };

  /* ---------------------------------------------------------------- theme toggle */
  var toggle = document.querySelector('.site-body-left-column-site-theme-toggle');
  var checkbox = toggle && toggle.querySelector('.checkbox-container');
  function applyTheme(theme) {
    var dark = theme === 'dark';
    body.classList.toggle('theme-dark', dark);
    body.classList.toggle('theme-light', !dark);
    document.documentElement.classList.remove('theme-dark-preload');
    if (toggle) {
      toggle.classList.toggle('is-dark', dark);
      checkbox.classList.toggle('is-enabled', dark);
      checkbox.setAttribute('aria-checked', dark ? 'true' : 'false');
    }
  }
  var theme = store.get('site-theme') === 'dark' ? 'dark' : 'light';
  applyTheme(theme);
  function flipTheme() {
    theme = theme === 'dark' ? 'light' : 'dark';
    store.set('site-theme', theme);
    applyTheme(theme);
  }
  if (checkbox) {
    checkbox.addEventListener('click', flipTheme);
    checkbox.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flipTheme(); }
    });
  }

  /* ---------------------------------------------------------------- file tree */
  var OPEN_KEY = 'nav-open-folders';
  var openFolders = {};
  try { openFolders = JSON.parse(store.get(OPEN_KEY, sessionStorage) || '{}') || {}; } catch (e) { openFolders = {}; }
  function setFolder(item, open) {
    item.classList.toggle('is-collapsed', !open);
    var row = item.querySelector(':scope > .tree-item-self');
    if (row) row.setAttribute('aria-expanded', open ? 'true' : 'false');
    var icon = item.querySelector(':scope > .tree-item-self .collapse-icon');
    if (icon) icon.classList.toggle('is-collapsed', !open);
  }
  document.querySelectorAll('.nav-view .tree-item-self.mod-collapsible').forEach(function (self) {
    var item = self.parentElement;
    var path = self.getAttribute('data-path');
    if (openFolders[path] === true) setFolder(item, true);
    if (openFolders[path] === false && !item.querySelector('.mod-active')) setFolder(item, false);
    function flip() {
      var open = item.classList.contains('is-collapsed');
      setFolder(item, open);
      openFolders[path] = open;
      store.set(OPEN_KEY, JSON.stringify(openFolders), sessionStorage);
    }
    self.addEventListener('click', flip);
    self.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); }
    });
  });
  document.querySelectorAll('.nav-view .tree-item-self:not(.mod-collapsible)').forEach(function (self) {
    self.addEventListener('click', function (e) {
      if (e.target.closest('a')) return;
      var a = self.querySelector('a');
      if (a) a.click();
    });
  });
  var active = document.querySelector('.nav-view .tree-item-self.mod-active');
  var navOuter = document.querySelector('.nav-view-outer');
  if (active && navOuter) {
    var r = active.getBoundingClientRect(), o = navOuter.getBoundingClientRect();
    if (r.bottom > o.bottom - 40) navOuter.scrollTop += r.top - o.top - o.height / 3;
  }

  /* ---------------------------------------------------------------- mobile menu */
  var menu = document.querySelector('.site-header .clickable-icon');
  var backdrop = document.querySelector('.nav-backdrop');
  var header = document.querySelector('.site-header');
  var left = document.querySelector('.site-body-left-column');
  function setMenu(open) {
    if (open && header && left) {
      var top = Math.max(0, header.getBoundingClientRect().bottom);
      left.style.top = top + 'px';
      left.style.height = (window.innerHeight - top) + 'px';
    }
    container.classList.toggle('is-left-column-open', open);
    if (menu) menu.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (menu) {
    menu.addEventListener('click', function () { setMenu(!container.classList.contains('is-left-column-open')); });
    menu.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); menu.click(); }
    });
  }
  if (backdrop) backdrop.addEventListener('click', function () { setMenu(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') setMenu(false); });

  /* ---------------------------------------------------------------- headings, anchors, outline */
  var sizer = document.querySelector('main .markdown-preview-sizer');
  var headings = sizer ? Array.prototype.slice.call(sizer.querySelectorAll('.publish-article-heading')) : [];
  function norm(s) { return (s || '').replace(/\s+/g, ' ').trim().toLowerCase(); }
  function findHeading(name) {
    var n = norm(name);
    var all = sizer ? sizer.querySelectorAll('[data-heading]') : [];
    for (var i = 0; i < all.length; i++) if (norm(all[i].getAttribute('data-heading')) === n) return all[i];
    return null;
  }
  function decodeHash(h) {
    h = (h || '').replace(/^#/, '');
    try { h = decodeURIComponent(h); } catch (e) { /* keep raw */ }
    return h;
  }
  function scrollToHash(hash) {
    var name = decodeHash(hash);
    if (!name) return false;
    var el = document.getElementById(name) || findHeading(name) || findHeading(name.replace(/\+/g, ' '));
    if (!el) return false;
    el.scrollIntoView({ block: 'start' });
    return true;
  }
  if (location.hash) {
    // links copied from Obsidian Publish may use '+' for spaces or a different case
    window.addEventListener('load', function () {
      var name = decodeHash(location.hash);
      if (!document.getElementById(name)) scrollToHash(location.hash);
    });
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest('a[href^="#"]');
    if (!a || a.classList.contains('tag') || e.defaultPrevented) return;
    var h = a.getAttribute('href');
    if (h.length > 1 && scrollToHash(h)) {
      e.preventDefault();
      history.pushState(null, '', h);
      setMenu(false);
    }
  });

  headings.forEach(function (h) {
    var icon = h.querySelector('.clickable-icon');
    if (!icon) return;
    icon.addEventListener('click', function (e) {
      e.stopPropagation();
      var url = location.origin + location.pathname + '#' + encodeURIComponent(h.getAttribute('data-heading')).replace(/%20/g, '+');
      var done = function () {
        icon.classList.add('is-copied');
        setTimeout(function () { icon.classList.remove('is-copied'); }, 1200);
      };
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, done); else done();
    });
  });

  // Outline highlight, as on Obsidian Publish: the last heading (page title included) whose top
  // is within 40px of the top of the content area; matched to the outline by heading text.
  var outlineItems = Array.prototype.slice.call(document.querySelectorAll('.outline-view .tree-item-self'));
  var pageTitle = sizer && sizer.querySelector('h1.page-header');
  var banner = document.querySelector('.archive-banner');
  if (outlineItems.length && headings.length === outlineItems.length) {
    var current = null, ticking = false;
    var titleItem = pageTitle ? outlineItems.filter(function (it) {
      return norm(it.getAttribute('data-heading')) === norm(pageTitle.textContent);
    })[0] || null : null;
    var update = function () {
      ticking = false;
      var top = Math.max(0, banner ? banner.getBoundingClientRect().bottom : 0);
      if (header && getComputedStyle(header).display !== 'none') top = Math.max(top, header.getBoundingClientRect().bottom);
      var item = null;
      if (pageTitle && pageTitle.getBoundingClientRect().top - top <= 40) item = titleItem;
      for (var i = 0; i < headings.length; i++) {
        if (headings[i].getBoundingClientRect().top - top <= 40) item = outlineItems[i]; else break;
      }
      if (item === current) return;
      if (current) current.classList.remove('mod-active');
      if (item) item.classList.add('mod-active');
      current = item;
    };
    window.addEventListener('scroll', function () {
      if (!ticking) { ticking = true; requestAnimationFrame(update); }
    }, { passive: true });
    window.addEventListener('resize', update);
    update();
  }

  /* ---------------------------------------------------------------- page preview on hover */
  var canHover = window.matchMedia && window.matchMedia('(hover: hover) and (min-width: 751px)').matches;
  if (!canHover || !window.fetch || !window.DOMParser) return;
  var cache = {};
  var popover = null, showTimer = null, hideTimer = null, currentLink = null;

  function loadMathJax(cb) {
    if (window.MathJax && window.MathJax.typesetPromise) return cb();
    if (!window.MathJax) {
      window.MathJax = {
        tex: { inlineMath: [['\\(', '\\)']], displayMath: [['\\[', '\\]']] },
        options: { ignoreHtmlClass: 'published-container', processHtmlClass: 'math' },
        startup: { typeset: false }
      };
      var s = document.createElement('script');
      s.src = 'https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js';
      s.async = true;
      document.head.appendChild(s);
    }
    var tries = 0;
    (function wait() {
      if (window.MathJax && window.MathJax.typesetPromise) return cb();
      if (++tries < 100) setTimeout(wait, 100);
    })();
  }
  function fetchPage(url) {
    if (!cache[url]) {
      cache[url] = fetch(url).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.text();
      }).then(function (t) { return new DOMParser().parseFromString(t, 'text/html'); });
    }
    return cache[url];
  }
  function hide() {
    clearTimeout(showTimer);
    if (popover) { popover.remove(); popover = null; }
    currentLink = null;
  }
  function place(pop, link) {
    var r = link.getBoundingClientRect();
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var x = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
    var y = r.bottom + 6;
    if (y + h > window.innerHeight - 8 && r.top - h - 6 > 8) y = r.top - h - 6;
    pop.style.left = x + 'px';
    pop.style.top = Math.max(8, y) + 'px';
  }
  function show(link) {
    var href = link.href.split('#');
    fetchPage(href[0]).then(function (doc) {
      if (currentLink !== link) return;
      var src = doc.querySelector('main .markdown-preview-sizer');
      if (!src) return;
      hide();
      currentLink = link;
      var pop = document.createElement('div');
      pop.className = 'popover hover-popover';
      var view = document.createElement('div');
      view.className = 'markdown-preview-view markdown-rendered';
      var sz = document.importNode(src, true);
      Array.prototype.forEach.call(sz.querySelectorAll('.mod-footer, iframe.signup-iframe, .el-iframe'), function (n) { n.remove(); });
      view.appendChild(sz);
      pop.appendChild(view);
      document.body.appendChild(pop);
      popover = pop;
      place(pop, link);
      pop.addEventListener('mouseenter', function () { clearTimeout(hideTimer); });
      pop.addEventListener('mouseleave', function () { hideTimer = setTimeout(hide, 300); });
      if (href[1]) {
        var name = decodeHash(href[1]).toLowerCase();
        var target = Array.prototype.filter.call(view.querySelectorAll('[data-heading]'), function (n) {
          return norm(n.getAttribute('data-heading')) === norm(name);
        })[0];
        if (target) view.scrollTop = target.offsetTop - 8;
      }
      if (view.querySelector('.math')) loadMathJax(function () { window.MathJax.typesetPromise([view]); });
    }).catch(function () { /* ignore preview failures */ });
  }
  document.addEventListener('mouseover', function (e) {
    var link = e.target.closest && e.target.closest('a.internal-link:not(.is-unresolved)');
    if (!link || (popover && popover.contains(link))) return;
    if (link.closest('.hover-popover')) return;
    clearTimeout(hideTimer);
    if (link === currentLink) return;
    clearTimeout(showTimer);
    currentLink = link;
    showTimer = setTimeout(function () { show(link); }, 300);
  });
  document.addEventListener('mouseout', function (e) {
    var link = e.target.closest && e.target.closest('a.internal-link');
    if (!link || link !== currentLink) return;
    if (e.relatedTarget && link.contains(e.relatedTarget)) return;
    clearTimeout(showTimer);
    hideTimer = setTimeout(hide, 300);
    if (!popover) currentLink = null;
  });
  window.addEventListener('scroll', function () { if (popover) hide(); }, { passive: true });
})();
