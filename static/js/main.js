/**
 * main.js — ResumeIQ core utilities
 *
 * Handles:
 *   - Theme persistence (dark/light) with localStorage + prefers-color-scheme
 *   - Sidebar toggle for mobile
 *   - Flash message auto-dismiss
 *   - Global AJAX helpers
 *   - Smooth scroll polyfill
 */

(function () {
  'use strict';

  /* ──────────────────────────────────────────────────────────────── *
   * Theme
   * ──────────────────────────────────────────────────────────────── */

  var THEME_KEY = 'riq-theme';

  function getStoredTheme() {
    return localStorage.getItem(THEME_KEY);
  }
  function getPreferredTheme() {
    var stored = getStoredTheme();
    if (stored) return stored;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem(THEME_KEY, theme);
    updateThemeToggleIcon(theme);
  }
  function toggleTheme() {
    var current = document.documentElement.getAttribute('data-theme') || 'light';
    applyTheme(current === 'dark' ? 'light' : 'dark');
  }
  function updateThemeToggleIcon(theme) {
    var sun  = document.getElementById('themeIconSun');
    var moon = document.getElementById('themeIconMoon');
    if (!sun || !moon) return;
    if (theme === 'dark') {
      sun.classList.add('d-none');
      moon.classList.remove('d-none');
    } else {
      moon.classList.add('d-none');
      sun.classList.remove('d-none');
    }
  }

  /* Apply immediately (before DOMContentLoaded) to prevent FOUC */
  applyTheme(getPreferredTheme());

  /* ──────────────────────────────────────────────────────────────── *
   * Sidebar
   * ──────────────────────────────────────────────────────────────── */

  function initSidebar() {
    var sidebar   = document.getElementById('sidebar');
    var overlay   = document.getElementById('sidebar-overlay');
    var hamburger = document.getElementById('sidebarToggle');
    if (!sidebar || !overlay) return;

    function openSidebar()  {
      sidebar.classList.add('open');
      overlay.classList.add('show');
      document.body.style.overflow = 'hidden';
    }
    function closeSidebar() {
      sidebar.classList.remove('open');
      overlay.classList.remove('show');
      document.body.style.overflow = '';
    }
    function isMobile() { return window.innerWidth < 992; }

    hamburger && hamburger.addEventListener('click', function () {
      sidebar.classList.contains('open') ? closeSidebar() : openSidebar();
    });
    overlay.addEventListener('click', closeSidebar);
    window.addEventListener('resize', function () {
      if (!isMobile()) closeSidebar();
    });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Flash messages
   * ──────────────────────────────────────────────────────────────── */

  function initFlashMessages() {
    var toasts = document.querySelectorAll('.flash-toast');
    toasts.forEach(function (t) {
      setTimeout(function () {
        t.style.opacity   = '0';
        t.style.transform = 'translateX(20px)';
        t.style.transition = 'opacity .3s ease, transform .3s ease';
        setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 320);
      }, 5000);
    });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Global fetch helper with error handling
   * ──────────────────────────────────────────────────────────────── */

  window.riqFetch = async function (url, options) {
    options = options || {};
    try {
      var response = await fetch(url, options);
      var body     = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        throw new Error(body.error || ('HTTP ' + response.status));
      }
      return body;
    } catch (err) {
      console.error('[ResumeIQ] Fetch error for ' + url + ':', err.message);
      throw err;
    }
  };

  /* ──────────────────────────────────────────────────────────────── *
   * Programmatic toast (used by pages that don't import RIQ_DASH)
   * ──────────────────────────────────────────────────────────────── */

  window.showToast = function (message, type, duration) {
    type     = type     || 'info';
    duration = (duration === undefined) ? 5000 : duration;

    var iconMap  = {
      success: 'bi-check-circle-fill',
      error:   'bi-x-circle-fill',
      warning: 'bi-exclamation-triangle-fill',
      info:    'bi-info-circle-fill',
      danger:  'bi-x-circle-fill',
    };
    var titleMap = { success:'Success', error:'Error', warning:'Warning', info:'Info', danger:'Error' };

    var stack = document.getElementById('flashStack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'flashStack';
      stack.className = 'flash-stack';
      document.body.appendChild(stack);
    }

    var toast = document.createElement('div');
    toast.className = 'flash-toast ' + type;
    toast.innerHTML =
      '<i class="bi ' + (iconMap[type] || 'bi-info-circle-fill') + ' flash-icon"></i>' +
      '<div class="flash-body">' +
        '<div class="flash-title">' + (titleMap[type] || 'Notice') + '</div>' +
        '<div class="flash-msg">'   + String(message).replace(/</g, '&lt;') + '</div>' +
      '</div>' +
      '<button class="flash-close" onclick="this.closest(\'.flash-toast\').remove()" aria-label="Close">' +
        '<i class="bi bi-x-lg"></i>' +
      '</button>';

    stack.appendChild(toast);

    if (duration > 0) {
      setTimeout(function () {
        toast.style.opacity   = '0';
        toast.style.transform = 'translateX(20px)';
        toast.style.transition = 'opacity .3s ease, transform .3s ease';
        setTimeout(function () { if (toast.parentNode) toast.parentNode.removeChild(toast); }, 320);
      }, duration);
    }

    return toast;
  };

  /* ──────────────────────────────────────────────────────────────── *
   * Smooth scroll for anchor links
   * ──────────────────────────────────────────────────────────────── */

  function initSmoothScroll() {
    document.querySelectorAll('a[href^="#"]').forEach(function (link) {
      link.addEventListener('click', function (e) {
        var id = link.getAttribute('href').slice(1);
        if (!id) return;
        var target = document.getElementById(id);
        if (target) {
          e.preventDefault();
          target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Tooltip initialisation (Bootstrap)
   * ──────────────────────────────────────────────────────────────── */

  function initTooltips() {
    if (typeof bootstrap === 'undefined') return;
    var els = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    els.forEach(function (el) { new bootstrap.Tooltip(el); });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Active sidebar link highlighting
   * ──────────────────────────────────────────────────────────────── */

  function highlightActiveSidebarLink() {
    var path = window.location.pathname;
    document.querySelectorAll('.sidebar-link').forEach(function (link) {
      var href = link.getAttribute('href') || '';
      var isActive = href === path || (href !== '/' && path.startsWith(href));
      link.classList.toggle('active', isActive);
    });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * DOMContentLoaded bootstrap
   * ──────────────────────────────────────────────────────────────── */

  document.addEventListener('DOMContentLoaded', function () {
    /* Theme toggle button */
    var toggle = document.getElementById('themeToggle');
    if (toggle) {
      toggle.addEventListener('click', function () { toggleTheme(); });
    }

    initSidebar();
    initFlashMessages();
    initSmoothScroll();
    initTooltips();
    highlightActiveSidebarLink();

    /* Expose theme utilities globally for other scripts */
    window.RIQ_THEME = {
      apply:  applyTheme,
      toggle: toggleTheme,
      current: function () { return document.documentElement.getAttribute('data-theme') || 'light'; },
      isDark:  function () { return window.RIQ_THEME.current() === 'dark'; },
    };
  });

}());
