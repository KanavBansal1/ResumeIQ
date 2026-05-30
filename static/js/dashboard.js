/**
 * dashboard.js — ResumeIQ chart engine and API utilities
 *
 * Exports (window globals):
 *   RIQ.Charts  — factory methods for every Chart.js visualization
 *   RIQ.Heatmap — CSS-based heatmap renderer
 *   RIQ.API     — fetch wrappers for every backend endpoint
 *   RIQ.Loading — loading-state management (spinner / skeleton)
 *   RIQ.Theme   — theme helper (current theme, color resolution)
 *   RIQ.Toast   — programmatic toast notifications
 *
 * Auto-initializes any canvas/div with data-riq-chart="…" attributes.
 */

(function (global) {
  'use strict';

  /* ──────────────────────────────────────────────────────────────── *
   * Shared helpers
   * ──────────────────────────────────────────────────────────────── */

  /** Read a CSS custom property from :root */
  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  /** Map 0–100 to a score colour */
  function scoreColor(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return '#16a34a';
    if (s >= 75) return '#22c55e';
    if (s >= 60) return '#eab308';
    if (s >= 40) return '#f97316';
    return '#ef4444';
  }

  /** Score → semantic level string */
  function scoreLevel(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return 'Excellent';
    if (s >= 75) return 'Good';
    if (s >= 60) return 'Average';
    if (s >= 40) return 'Below avg';
    return 'Poor';
  }

  /** Score → CSS heatmap class */
  function hmClass(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return 'hm-excellent';
    if (s >= 75) return 'hm-good';
    if (s >= 60) return 'hm-average';
    if (s >= 40) return 'hm-below';
    if (s  > 0)  return 'hm-poor';
    return 'hm-missing';
  }

  /** Escape HTML entities */
  function esc(s) {
    return String(s || '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Theme
   * ──────────────────────────────────────────────────────────────── */

  var Theme = {
    /** Is the dark theme currently active? */
    isDark: function () {
      return document.documentElement.getAttribute('data-theme') === 'dark';
    },

    /** Neutral grid / label colours that adapt to the current theme */
    gridColor: function () {
      return Theme.isDark() ? 'rgba(255,255,255,.07)' : 'rgba(0,0,0,.06)';
    },
    labelColor: function () {
      return Theme.isDark() ? '#94a3b8' : '#64748b';
    },
    tickColor: function () {
      return Theme.isDark() ? '#64748b' : '#94a3b8';
    },
    cardBg: function () {
      return Theme.isDark() ? '#1e293b' : '#ffffff';
    },
    borderColor: function () {
      return Theme.isDark() ? '#334155' : '#e2e8f0';
    },
  };

  /* ──────────────────────────────────────────────────────────────── *
   * Chart defaults (applied once before any chart is created)
   * ──────────────────────────────────────────────────────────────── */

  function applyChartDefaults() {
    if (typeof Chart === 'undefined') return;
    Chart.defaults.font.family = "'Inter', system-ui, sans-serif";
    Chart.defaults.font.size   = 12;
    Chart.defaults.color       = Theme.labelColor();
    Chart.defaults.animation   = { duration: 900, easing: 'easeOutQuart' };
  }

  /* Registered chart instances — used for theme-refresh */
  var _registry = {};
  function _reg(id, instance) {
    if (_registry[id]) { try { _registry[id].destroy(); } catch (_) {} }
    _registry[id] = instance;
    return instance;
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Charts
   * ──────────────────────────────────────────────────────────────── */

  var Charts = {

    /**
     * ATS score doughnut gauge.
     *
     * @param {string}  canvasId   – canvas element id
     * @param {number}  score      – 0–100
     * @param {object}  opts       – { grade, cutout, animDuration }
     * @returns Chart instance
     */
    createGauge: function (canvasId, score, opts) {
      opts  = opts || {};
      score = parseFloat(score) || 0;
      var canvas = document.getElementById(canvasId);
      if (!canvas) return null;

      var remaining = 100 - score;
      var sColor    = scoreColor(score);
      var trackColor = Theme.isDark() ? 'rgba(255,255,255,.10)' : '#e2e8f0';

      var chart = new Chart(canvas, {
        type: 'doughnut',
        data: {
          datasets: [{
            data: [score, remaining],
            backgroundColor: [sColor, trackColor],
            borderWidth: 0,
            hoverOffset: 0,
          }],
        },
        options: {
          cutout: opts.cutout || '74%',
          responsive: true,
          animation: { duration: opts.animDuration || 1200, easing: 'easeOutQuart' },
          plugins: {
            legend:  { display: false },
            tooltip: { enabled: false },
          },
        },
      });

      /* Overlay centre text (if a sibling .gauge-overlay exists) */
      var wrap    = canvas.closest('.gauge-container') || canvas.parentElement;
      var overlay = wrap && wrap.querySelector('.gauge-overlay, .gauge-center');
      if (overlay) {
        var numEl   = overlay.querySelector('.gauge-number, .gauge-score-val, .gauge-score');
        var gradeEl = overlay.querySelector('.gauge-grade-text, .grade-badge, .gaugeBadge');
        if (numEl) {
          numEl.textContent  = Math.round(score);
          numEl.style.color  = sColor;
        }
        if (gradeEl && opts.grade) {
          gradeEl.textContent = opts.grade;
          gradeEl.style.color = sColor;
        }
      }

      return _reg(canvasId, chart);
    },

    /**
     * Section-scores radar chart.
     *
     * @param {string}   canvasId
     * @param {string[]} labels  – axis labels
     * @param {number[]} values  – 0–100 per axis
     * @param {object}   opts    – { label, pointColors }
     */
    createRadar: function (canvasId, labels, values, opts) {
      opts = opts || {};
      var canvas = document.getElementById(canvasId);
      if (!canvas) return null;

      var pointColors = opts.pointColors || values.map(scoreColor);

      var chart = new Chart(canvas, {
        type: 'radar',
        data: {
          labels: labels,
          datasets: [{
            label: opts.label || 'Score',
            data:  values,
            backgroundColor: 'rgba(37,99,235,.10)',
            borderColor: '#2563eb',
            borderWidth: 2,
            pointBackgroundColor: pointColors,
            pointBorderColor: '#fff',
            pointBorderWidth: 1.5,
            pointRadius: 4,
            pointHoverRadius: 6,
          }],
        },
        options: {
          responsive: true,
          scales: {
            r: {
              min: 0, max: 100,
              ticks: {
                stepSize: 25,
                font: { size: 10 },
                color: Theme.tickColor(),
                backdropColor: 'transparent',
              },
              grid:        { color: Theme.gridColor() },
              angleLines:  { color: Theme.gridColor() },
              pointLabels: { color: Theme.labelColor(), font: { size: 11, weight: '600' } },
            },
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  return ' ' + ctx.label + ': ' + ctx.raw + ' — ' + scoreLevel(ctx.raw);
                },
              },
            },
          },
        },
      });

      return _reg(canvasId, chart);
    },

    /**
     * Skill gap doughnut (present vs missing).
     *
     * @param {string} canvasId
     * @param {number} presentCount
     * @param {number} missingCount
     */
    createSkillDonut: function (canvasId, presentCount, missingCount) {
      var canvas = document.getElementById(canvasId);
      if (!canvas) return null;

      var total = (presentCount + missingCount) || 1;

      var chart = new Chart(canvas, {
        type: 'doughnut',
        data: {
          labels: ['Present', 'Missing'],
          datasets: [{
            data: [presentCount, missingCount],
            backgroundColor: ['#16a34a', '#ef4444'],
            borderColor: [Theme.cardBg(), Theme.cardBg()],
            borderWidth: 2,
            hoverOffset: 4,
          }],
        },
        options: {
          cutout: '64%',
          responsive: true,
          animation: { duration: 1000 },
          plugins: {
            legend: {
              position: 'bottom',
              labels: {
                font: { size: 11 },
                color: Theme.labelColor(),
                boxWidth: 12,
                padding: 12,
              },
            },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  var pct = Math.round(ctx.raw / total * 100);
                  return ' ' + ctx.label + ': ' + ctx.raw + ' (' + pct + '%)';
                },
              },
            },
          },
        },
      });

      return _reg(canvasId, chart);
    },

    /**
     * Score history line chart.
     *
     * @param {string}   canvasId
     * @param {number[]} scores     – chronological ATS scores
     * @param {string[]} labels     – x-axis labels (e.g. '#1', '#2')
     */
    createScoreHistory: function (canvasId, scores, labels) {
      var canvas = document.getElementById(canvasId);
      if (!canvas) return null;

      var pointColors = scores.map(scoreColor);

      var chart = new Chart(canvas, {
        type: 'line',
        data: {
          labels: labels,
          datasets: [{
            label: 'ATS Score',
            data: scores,
            borderColor: '#2563eb',
            backgroundColor: 'rgba(37,99,235,.08)',
            tension: 0.4,
            fill: true,
            pointRadius: 5,
            pointHoverRadius: 7,
            pointBackgroundColor: pointColors,
            pointBorderColor: '#fff',
            pointBorderWidth: 2,
            borderWidth: 2.5,
          }],
        },
        options: {
          responsive: true,
          scales: {
            y: {
              min: 0, max: 100,
              grid:  { color: Theme.gridColor() },
              ticks: { color: Theme.labelColor(), stepSize: 25 },
            },
            x: {
              grid:  { display: false },
              ticks: { color: Theme.labelColor() },
            },
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  return ' Score: ' + ctx.raw + ' — ' + scoreLevel(ctx.raw);
                },
              },
            },
          },
        },
      });

      return _reg(canvasId, chart);
    },

    /**
     * Horizontal bar chart for score breakdown factors.
     *
     * @param {string} canvasId
     * @param {object} breakdown  – { keyword_match_score, semantic_score, … }
     */
    createBreakdownBars: function (canvasId, breakdown) {
      var canvas = document.getElementById(canvasId);
      if (!canvas || !breakdown) return null;

      var factors = [
        { label: 'Semantic Similarity', key: 'semantic_score',             weight: 30 },
        { label: 'Keyword Coverage',    key: 'keyword_match_score',        weight: 25 },
        { label: 'Section Completeness',key: 'section_completeness_score', weight: 20 },
        { label: 'Skill Match',         key: 'skill_match_score',          weight: 15 },
        { label: 'Formatting',          key: 'formatting_score',           weight: 10 },
      ];
      var labels = factors.map(function (f) { return f.label + ' (' + f.weight + '%)'; });
      var values = factors.map(function (f) { return parseFloat(breakdown[f.key] || 0); });
      var colors = values.map(scoreColor);

      var chart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: labels,
          datasets: [{
            data: values,
            backgroundColor: colors,
            borderRadius: 4,
            borderWidth: 0,
          }],
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          scales: {
            x: {
              min: 0, max: 100,
              grid:  { color: Theme.gridColor() },
              ticks: { color: Theme.labelColor(), stepSize: 25 },
            },
            y: {
              grid:  { display: false },
              ticks: { color: Theme.labelColor(), font: { size: 11 } },
            },
          },
          plugins: {
            legend:  { display: false },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  return ' ' + Math.round(ctx.raw) + ' / 100  (' + scoreLevel(ctx.raw) + ')';
                },
              },
            },
          },
        },
      });

      return _reg(canvasId, chart);
    },

    /**
     * Keyword frequency bar chart (top N keywords from density dict).
     *
     * @param {string} canvasId
     * @param {object} densityDict  – { keyword: count }
     * @param {number} topN
     */
    createKeywordBars: function (canvasId, densityDict, topN) {
      var canvas = document.getElementById(canvasId);
      if (!canvas || !densityDict) return null;

      topN = topN || 10;
      var sorted = Object.entries(densityDict)
        .sort(function (a, b) { return b[1] - a[1]; })
        .slice(0, topN);

      var labels = sorted.map(function (p) { return p[0]; });
      var values = sorted.map(function (p) { return p[1]; });

      var chart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: labels,
          datasets: [{
            data: values,
            backgroundColor: 'rgba(37,99,235,.70)',
            hoverBackgroundColor: '#2563eb',
            borderRadius: 4,
            borderWidth: 0,
          }],
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          scales: {
            x: {
              beginAtZero: true,
              grid:  { color: Theme.gridColor() },
              ticks: { color: Theme.labelColor(), precision: 0 },
            },
            y: {
              grid:  { display: false },
              ticks: { color: Theme.labelColor(), font: { size: 11 } },
            },
          },
          plugins: {
            legend:  { display: false },
            tooltip: {
              callbacks: {
                label: function (ctx) { return ' Appears ' + ctx.raw + ' time(s)'; },
              },
            },
          },
        },
      });

      return _reg(canvasId, chart);
    },

    /**
     * Re-apply theme-aware colours to all registered charts.
     * Call this after a dark/light mode toggle.
     */
    updateTheme: function () {
      applyChartDefaults();
      Object.values(_registry).forEach(function (chart) {
        if (!chart || !chart.config) return;

        /* Update grid/tick colours across all scales */
        var scales = chart.options.scales || {};
        Object.values(scales).forEach(function (scale) {
          if (scale.grid)        scale.grid.color        = Theme.gridColor();
          if (scale.ticks)       scale.ticks.color       = Theme.tickColor();
          if (scale.angleLines)  scale.angleLines.color  = Theme.gridColor();
          if (scale.pointLabels) scale.pointLabels.color = Theme.labelColor();
        });

        /* Update legend text colour */
        if (chart.options.plugins && chart.options.plugins.legend) {
          var lbl = chart.options.plugins.legend.labels;
          if (lbl) lbl.color = Theme.labelColor();
        }

        /* Update doughnut track colour */
        if (chart.config.type === 'doughnut') {
          var ds = chart.data.datasets[0];
          if (ds && ds.backgroundColor && ds.backgroundColor.length === 2) {
            ds.backgroundColor[1] = Theme.isDark()
              ? 'rgba(255,255,255,.10)' : '#e2e8f0';
          }
          if (ds && ds.borderColor) {
            ds.borderColor = Theme.isDark()
              ? Array(ds.data.length).fill('#1e293b')
              : Array(ds.data.length).fill('#fff');
          }
        }

        chart.update('none');  /* 'none' = skip animation on theme change */
      });
    },

    /** Destroy and unregister all charts (useful on SPA navigation) */
    destroyAll: function () {
      Object.values(_registry).forEach(function (c) {
        try { c.destroy(); } catch (_) {}
      });
      _registry = {};
    },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * Heatmap
   * ──────────────────────────────────────────────────────────────── */

  var Heatmap = {
    /**
     * Render a CSS heatmap grid into containerId from data.
     *
     * @param {string} containerId
     * @param {object} data  – { dim: score } or { dim: { score, level, label } }
     * @param {object} opts  – { labelMap }
     */
    render: function (containerId, data, opts) {
      var el = document.getElementById(containerId);
      if (!el || !data) return;
      opts = opts || {};

      var labelMap = opts.labelMap || {
        skills:       'Skills',
        education:    'Education',
        experience:   'Experience',
        projects:     'Projects',
        certifications: 'Certs',
        keywords:     'Keywords',
        formatting:   'Format',
        semantic_fit: 'Semantic',
      };

      var entries = Object.entries(data);
      if (!entries.length) { el.innerHTML = '<p style="font-size:.8rem;color:var(--txt-muted);">No data.</p>'; return; }

      var html = entries.map(function (pair, i) {
        var key = pair[0];
        var val = pair[1];
        var score = typeof val === 'object' ? parseFloat(val.score || 0) : parseFloat(val || 0);
        var level = typeof val === 'object' && val.level ? val.level : scoreLevel(score).toLowerCase().replace(' ', '-');
        var label = labelMap[key] || key.replace(/_/g,' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); });

        return '<div class="heatmap-cell ' + hmClass(score) + '" ' +
          'title="' + esc(label) + ': ' + Math.round(score) + '/100 — ' + esc(scoreLevel(score)) + '" ' +
          'style="animation-delay:' + (i * 0.04) + 's;">' +
          '<span class="heatmap-cell-label">' + esc(label) + '</span>' +
          '<span class="heatmap-cell-score">' + Math.round(score) + '</span>' +
          '<span class="heatmap-cell-level">' + esc(scoreLevel(score)) + '</span>' +
        '</div>';
      }).join('');

      el.className = 'heatmap-grid';
      el.innerHTML  = html;
    },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * Score bar renderer (CSS-based, not Chart.js)
   * ──────────────────────────────────────────────────────────────── */

  var ScoreBars = {
    /**
     * Render a group of labelled score bars into containerId.
     *
     * @param {string} containerId
     * @param {Array}  rows  – [{ label, score, weight? }]
     */
    render: function (containerId, rows) {
      var el = document.getElementById(containerId);
      if (!el || !rows) return;

      var html = '<div class="score-bar-group">' +
        rows.map(function (r, i) {
          var score = parseFloat(r.score || 0);
          var color = scoreColor(score);
          var label = r.label + (r.weight ? ' (' + r.weight + '%)' : '');
          return '<div class="score-bar-row anim-delay-' + (i + 1) + '">' +
            '<div class="score-bar-label" title="' + esc(r.label) + '">' + esc(label) + '</div>' +
            '<div class="score-bar-track">' +
              '<div class="score-bar-fill" style="width:' + score + '%;background:' + color + ';"></div>' +
            '</div>' +
            '<div class="score-bar-val" style="color:' + color + ';">' + Math.round(score) + '</div>' +
          '</div>';
        }).join('') +
      '</div>';

      el.innerHTML = html;
    },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * Loading states
   * ──────────────────────────────────────────────────────────────── */

  var Loading = {
    /** Replace an element's content with a spinner */
    show: function (el, label) {
      if (!el) return;
      el.__riq_backup = el.innerHTML;
      el.innerHTML =
        '<div class="flex-center" style="padding:1.5rem;gap:.6rem;flex-direction:column;">' +
          '<div class="riq-spinner"></div>' +
          (label ? '<div style="font-size:.8rem;color:var(--txt-muted);">' + esc(label) + '</div>' : '') +
        '</div>';
    },

    /** Restore element to its previous content */
    hide: function (el) {
      if (!el || el.__riq_backup === undefined) return;
      el.innerHTML = el.__riq_backup;
      delete el.__riq_backup;
    },

    /** Fill element with skeleton rows */
    skeleton: function (el, rows) {
      if (!el) return;
      rows = rows || 3;
      var widths = ['w-full', 'w-90', 'w-70', 'w-50'];
      el.innerHTML = Array.from({ length: rows }, function (_, i) {
        return '<div class="skeleton skeleton-text ' + widths[i % widths.length] + '" ' +
          'style="animation-delay:' + (i * 0.08) + 's;"></div>';
      }).join('') + '<div class="skeleton skeleton-card mt-2"></div>';
    },

    /** Show full-page loader */
    pageShow: function (label) {
      var div = document.getElementById('riq-page-loader') || (function () {
        var d = document.createElement('div');
        d.id = 'riq-page-loader';
        d.className = 'page-loader';
        document.body.appendChild(d);
        return d;
      }());
      div.innerHTML =
        '<div class="riq-spinner lg"></div>' +
        '<div style="font-size:.85rem;color:var(--txt-muted);">' + esc(label || 'Loading…') + '</div>';
      div.style.display = '';
    },

    pageHide: function () {
      var el = document.getElementById('riq-page-loader');
      if (el) el.style.display = 'none';
    },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * Toast notifications
   * ──────────────────────────────────────────────────────────────── */

  var Toast = {
    _stack: function () {
      var s = document.getElementById('flashStack');
      if (!s) {
        s = document.createElement('div');
        s.id = 'flashStack';
        s.className = 'flash-stack';
        document.body.appendChild(s);
      }
      return s;
    },

    /**
     * Show a toast message.
     * @param {string} message
     * @param {string} type     – success | error | warning | info
     * @param {number} duration – ms before auto-dismiss (0 = no auto-dismiss)
     */
    show: function (message, type, duration) {
      type     = type     || 'info';
      duration = duration === undefined ? 5000 : duration;

      var iconMap  = { success:'bi-check-circle-fill', error:'bi-x-circle-fill', warning:'bi-exclamation-triangle-fill', info:'bi-info-circle-fill', danger:'bi-x-circle-fill' };
      var titleMap = { success:'Success', error:'Error', warning:'Warning', info:'Info', danger:'Error' };

      var toast = document.createElement('div');
      toast.className = 'flash-toast ' + type;
      toast.innerHTML =
        '<i class="bi ' + (iconMap[type] || 'bi-info-circle-fill') + ' flash-icon"></i>' +
        '<div class="flash-body">' +
          '<div class="flash-title">' + esc(titleMap[type] || 'Notice') + '</div>' +
          '<div class="flash-msg">'   + esc(message) + '</div>' +
        '</div>' +
        '<button class="flash-close" onclick="this.closest(\'.flash-toast\').remove()" aria-label="Close">' +
          '<i class="bi bi-x-lg"></i>' +
        '</button>';

      Toast._stack().appendChild(toast);

      if (duration > 0) {
        setTimeout(function () {
          toast.style.opacity   = '0';
          toast.style.transform = 'translateX(20px)';
          toast.style.transition = 'opacity .3s, transform .3s';
          setTimeout(function () { toast.remove(); }, 300);
        }, duration);
      }

      return toast;
    },

    success: function (msg, dur) { return Toast.show(msg, 'success', dur); },
    error:   function (msg, dur) { return Toast.show(msg, 'error',   dur); },
    warning: function (msg, dur) { return Toast.show(msg, 'warning', dur); },
    info:    function (msg, dur) { return Toast.show(msg, 'info',    dur); },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * API
   * ──────────────────────────────────────────────────────────────── */

  var API = {
    _base: '',

    _fetch: async function (url, opts) {
      opts = opts || {};
      var response = await fetch(API._base + url, opts);
      if (!response.ok) {
        var body = {};
        try { body = await response.json(); } catch (_) {}
        throw new Error(body.error || ('HTTP ' + response.status));
      }
      return response.json();
    },

    /** GET /api/stats */
    getStats: async function () {
      return API._fetch('/api/stats');
    },

    /** GET /api/health */
    health: async function () {
      return API._fetch('/api/health');
    },

    /** POST /api/resume/upload — formData must contain 'file' */
    uploadResume: async function (formData) {
      return API._fetch('/api/resume/upload', { method: 'POST', body: formData });
    },

    /** POST /api/resume/:id/parse */
    parseResume: async function (resumeId) {
      return API._fetch('/api/resume/' + resumeId + '/parse', { method: 'POST' });
    },

    /** GET /api/resume/:id */
    getResume: async function (resumeId) {
      return API._fetch('/api/resume/' + resumeId);
    },

    /** DELETE /api/resume/:id */
    deleteResume: async function (resumeId) {
      return API._fetch('/api/resume/' + resumeId, { method: 'DELETE' });
    },

    /**
     * POST /api/analysis/run
     * @param {string} resumeId
     * @param {string} jdText
     * @param {string} jdTitle   optional
     * @param {string} jdCompany optional
     */
    runAnalysis: async function (resumeId, jdText, jdTitle, jdCompany) {
      return API._fetch('/api/analysis/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          resume_id:  resumeId,
          jd_text:    jdText,
          jd_title:   jdTitle   || '',
          jd_company: jdCompany || '',
        }),
      });
    },

    /** GET /api/analysis/:id */
    getAnalysis: async function (analysisId) {
      return API._fetch('/api/analysis/' + analysisId);
    },

    /** GET /api/analysis/:id/scores */
    getScores: async function (analysisId) {
      return API._fetch('/api/analysis/' + analysisId + '/scores');
    },

    /** GET /api/analysis/history?page=&per_page= */
    getHistory: async function (page, perPage) {
      return API._fetch('/api/analysis/history?page=' + (page || 1) + '&per_page=' + (perPage || 10));
    },

    /**
     * POST /api/interview/generate
     * @param {string} analysisId
     */
    generateInterview: async function (analysisId) {
      return API._fetch('/api/interview/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ analysis_id: analysisId }),
      });
    },

    /** GET /api/interview/:id */
    getInterview: async function (sessionId) {
      return API._fetch('/api/interview/' + sessionId);
    },

    /** GET /api/interview/:id/readiness */
    getReadiness: async function (sessionId) {
      return API._fetch('/api/interview/' + sessionId + '/readiness');
    },
  };


  /* ──────────────────────────────────────────────────────────────── *
   * Dark-mode MutationObserver — auto-update charts on theme change
   * ──────────────────────────────────────────────────────────────── */

  function watchTheme() {
    var observer = new MutationObserver(function (mutations) {
      mutations.forEach(function (m) {
        if (m.attributeName === 'data-theme') {
          Charts.updateTheme();
        }
      });
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  }


  /* ──────────────────────────────────────────────────────────────── *
   * Auto-initializer — scans [data-riq-chart] elements
   *
   * Supported values of data-riq-chart:
   *   "gauge"       – requires data-score, optional data-grade
   *   "radar"       – requires data-labels (JSON), data-values (JSON)
   *   "donut"       – requires data-present, data-missing
   *   "history"     – requires data-scores (JSON), data-labels (JSON)
   *   "breakdown"   – requires data-breakdown (JSON object)
   *   "keywords"    – requires data-density (JSON object)
   *   "heatmap"     – div, requires data-heatmap (JSON object)
   * ──────────────────────────────────────────────────────────────── */

  function autoInit() {
    document.querySelectorAll('[data-riq-chart]').forEach(function (el) {
      var type = el.dataset.riqChart;

      try {
        if (type === 'gauge') {
          Charts.createGauge(el.id, el.dataset.score, {
            grade: el.dataset.grade,
          });

        } else if (type === 'radar') {
          var labels = JSON.parse(el.dataset.labels || '[]');
          var values = JSON.parse(el.dataset.values || '[]');
          Charts.createRadar(el.id, labels, values);

        } else if (type === 'donut') {
          Charts.createSkillDonut(el.id,
            parseInt(el.dataset.present || 0),
            parseInt(el.dataset.missing || 0)
          );

        } else if (type === 'history') {
          var scores = JSON.parse(el.dataset.scores || '[]');
          var hlbls  = JSON.parse(el.dataset.labels  || '[]');
          Charts.createScoreHistory(el.id, scores, hlbls);

        } else if (type === 'breakdown') {
          var bd = JSON.parse(el.dataset.breakdown || '{}');
          Charts.createBreakdownBars(el.id, bd);

        } else if (type === 'keywords') {
          var density = JSON.parse(el.dataset.density || '{}');
          Charts.createKeywordBars(el.id, density, parseInt(el.dataset.topn || 10));

        } else if (type === 'heatmap') {
          var hmData = JSON.parse(el.dataset.heatmap || '{}');
          Heatmap.render(el.id, hmData);
        }
      } catch (err) {
        console.warn('[RIQ] Auto-init failed for #' + el.id + ':', err.message);
      }
    });
  }


  /* ──────────────────────────────────────────────────────────────── *
   * Dashboard-specific init
   * Reads from window.RIQ (set by dashboard.html inline script)
   * ──────────────────────────────────────────────────────────────── */

  function initDashboard() {
    var RIQData = global.RIQ;
    if (!RIQData) return;

    var L = RIQData.latest;
    if (!L)  return;  /* no analyses yet */

    applyChartDefaults();

    var score = parseFloat(L.ats_score || 0);

    /* ATS Gauge */
    Charts.createGauge('atsGaugeChart', score, { grade: L.ats_grade });

    /* Score breakdown bars (CSS) */
    ScoreBars.render('breakdownBars', [
      { label: 'Semantic Match',     score: (L.ats_breakdown || {}).semantic_score             || 0, weight: 30 },
      { label: 'Keyword Coverage',   score: (L.ats_breakdown || {}).keyword_match_score        || 0, weight: 25 },
      { label: 'Section Completeness',score:(L.ats_breakdown || {}).section_completeness_score || 0, weight: 20 },
      { label: 'Skill Match',        score: (L.ats_breakdown || {}).skill_match_score          || 0, weight: 15 },
      { label: 'Formatting',         score: (L.ats_breakdown || {}).formatting_score           || 0, weight: 10 },
    ]);

    /* Section radar */
    var ss = L.section_scores || {};
    var secLabels = ['Skills', 'Education', 'Experience', 'Projects', 'Certs'];
    var secVals   = [
      parseFloat(ss.skills         || 0),
      parseFloat(ss.education      || 0),
      parseFloat(ss.experience     || 0),
      parseFloat(ss.projects       || 0),
      parseFloat(ss.certifications || 0),
    ];
    Charts.createRadar('sectionRadarChart', secLabels, secVals);

    /* Skill donut */
    Charts.createSkillDonut('skillDonutChart',
      (L.present_skills || []).length,
      (L.missing_skills || []).length
    );

    /* Heatmap */
    if (L.strength_heatmap) {
      Heatmap.render('heatmapGrid', L.strength_heatmap);
    }

    /* Score history */
    var analyses = RIQData.analyses || [];
    if (analyses.length > 1) {
      var reversed = analyses.slice().reverse();
      Charts.createScoreHistory('historyLineChart',
        reversed.map(function (a) { return parseFloat(a.ats_score || 0); }),
        reversed.map(function (_, i) { return '#' + (i + 1); })
      );
    }

    /* Metric pills */
    _populateMetricPills(L);
  }

  function _populateMetricPills(L) {
    var el = document.getElementById('metricPills');
    if (!el || !L) return;

    var pills = [
      { label: 'Confidence',       val: Math.round(L.confidence_score  || 0) + '%', icon: 'bi-shield-check',       col: 'var(--c-primary)' },
      { label: 'Hire Probability', val: Math.round(L.hiring_probability|| 0) + '%', icon: 'bi-person-check',       col: 'var(--c-success)' },
      { label: 'Stuffing',         val: L.stuffing_detected ? 'Detected' : 'Clean', icon: 'bi-exclamation-triangle', col: L.stuffing_detected ? 'var(--c-danger)' : 'var(--c-success)' },
      { label: 'Industry',         val: (L.industry_detected || 'N/A').split(' ')[0], icon: 'bi-buildings',        col: 'var(--c-info)' },
    ];

    el.innerHTML = pills.map(function (p) {
      return '<div class="col-6">' +
        '<div style="background:var(--bg);border:1px solid var(--border);border-radius:var(--radius-sm);padding:.5rem .7rem;">' +
          '<div style="font-size:.7rem;color:var(--txt-muted);margin-bottom:2px;"><i class="bi ' + p.icon + '" style="color:' + p.col + ';margin-right:3px;"></i>' + p.label + '</div>' +
          '<div style="font-size:.88rem;font-weight:700;color:' + p.col + ';">' + esc(p.val) + '</div>' +
        '</div>' +
      '</div>';
    }).join('');
  }


  /* ──────────────────────────────────────────────────────────────── *
   * DOMContentLoaded bootstrap
   * ──────────────────────────────────────────────────────────────── */

  document.addEventListener('DOMContentLoaded', function () {
    applyChartDefaults();
    watchTheme();
    autoInit();
    initDashboard();

    /* Auto-dismiss existing flash toasts from Jinja */
    document.querySelectorAll('.flash-toast').forEach(function (t) {
      setTimeout(function () {
        t.style.opacity = '0';
        t.style.transform = 'translateX(20px)';
        t.style.transition = 'opacity .3s, transform .3s';
        setTimeout(function () { t.remove(); }, 300);
      }, 5000);
    });
  });


  /* ──────────────────────────────────────────────────────────────── *
   * Expose to window
   * ──────────────────────────────────────────────────────────────── */

  global.RIQ_DASH = {
    Charts:    Charts,
    Heatmap:   Heatmap,
    ScoreBars: ScoreBars,
    Loading:   Loading,
    Toast:     Toast,
    API:       API,
    Theme:     Theme,
    scoreColor: scoreColor,
    scoreLevel: scoreLevel,
    hmClass:    hmClass,
  };

  /* Also expose individual utilities at top level for convenience */
  global.RIQ_DASH_CHARTS  = Charts;
  global.RIQ_DASH_API     = API;
  global.RIQ_DASH_TOAST   = Toast;
  global.RIQ_DASH_LOADING = Loading;

}(window));
