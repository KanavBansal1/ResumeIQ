/**
 * charts.js — ResumeIQ Chart.js helpers
 *
 * Thin re-export layer.  All heavy chart logic lives in dashboard.js
 * which exposes window.RIQ_DASH.  This file exists so templates can
 * reference `charts.js` independently and also adds page-specific
 * chart init triggered from `data-riq-chart` attributes on any page.
 *
 * Usage in templates:
 *   <canvas id="myGauge" data-riq-chart="gauge" data-score="72" data-grade="B+"></canvas>
 *   <div   id="myHeatmap" data-riq-chart="heatmap" data-heatmap='{"skills":82}'></div>
 */

(function () {
  'use strict';

  /* ──────────────────────────────────────────────────────────────── *
   * Score → colour helpers (standalone, for pages that load only
   * charts.js without dashboard.js)
   * ──────────────────────────────────────────────────────────────── */

  function scoreColor(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return '#16a34a';
    if (s >= 75) return '#22c55e';
    if (s >= 60) return '#eab308';
    if (s >= 40) return '#f97316';
    return '#ef4444';
  }

  function scoreLevel(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return 'Excellent';
    if (s >= 75) return 'Good';
    if (s >= 60) return 'Average';
    if (s >= 40) return 'Below avg';
    return 'Poor';
  }

  function isDark() {
    return document.documentElement.getAttribute('data-theme') === 'dark';
  }
  function gridColor()  { return isDark() ? 'rgba(255,255,255,.07)' : 'rgba(0,0,0,.06)'; }
  function labelColor() { return isDark() ? '#94a3b8' : '#64748b'; }

  /* ──────────────────────────────────────────────────────────────── *
   * Standalone gauge (works even if dashboard.js isn't loaded)
   * ──────────────────────────────────────────────────────────────── */

  function createGaugeStandalone(canvasId, score, grade) {
    var canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === 'undefined') return null;

    score = parseFloat(score) || 0;
    var sColor  = scoreColor(score);
    var track   = isDark() ? 'rgba(255,255,255,.10)' : '#e2e8f0';

    var chart = new Chart(canvas, {
      type: 'doughnut',
      data: {
        datasets: [{
          data: [score, 100 - score],
          backgroundColor: [sColor, track],
          borderWidth: 0,
          hoverOffset: 0,
        }],
      },
      options: {
        cutout: '74%',
        responsive: true,
        animation: { duration: 1100, easing: 'easeOutQuart' },
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
      },
    });

    /* Populate overlay text if present */
    var wrap    = canvas.closest('.gauge-container, .gauge-wrap') || canvas.parentElement;
    var numEl   = wrap && wrap.querySelector('.gauge-number, .gauge-score-val, .gauge-score');
    var gradeEl = wrap && wrap.querySelector('.grade-badge, .gauge-grade, .gaugeBadge');
    if (numEl) { numEl.textContent = Math.round(score); numEl.style.color = sColor; }
    if (gradeEl && grade) { gradeEl.textContent = grade; gradeEl.style.color = sColor; }

    return chart;
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Standalone heatmap (DOM-only, no Chart.js required)
   * ──────────────────────────────────────────────────────────────── */

  function hmClass(s) {
    s = parseFloat(s) || 0;
    if (s >= 90) return 'hm-excellent';
    if (s >= 75) return 'hm-good';
    if (s >= 60) return 'hm-average';
    if (s >= 40) return 'hm-below';
    if (s  > 0)  return 'hm-poor';
    return 'hm-missing';
  }

  function renderHeatmapStandalone(containerId, data) {
    var el = document.getElementById(containerId);
    if (!el || !data) return;

    var entries = Object.entries(data);
    if (!entries.length) { el.innerHTML = '<p style="font-size:.8rem;color:var(--txt-muted);">No data.</p>'; return; }

    el.className = 'heatmap-grid';
    el.innerHTML = entries.map(function (pair, i) {
      var key   = pair[0];
      var val   = pair[1];
      var score = typeof val === 'object' ? parseFloat(val.score || 0) : parseFloat(val || 0);
      var label = key.replace(/_/g, ' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); });
      return '<div class="heatmap-cell ' + hmClass(score) + '" ' +
        'title="' + label + ': ' + Math.round(score) + '/100 — ' + scoreLevel(score) + '" ' +
        'style="animation-delay:' + (i * 0.04) + 's;">' +
        '<span class="heatmap-cell-label">' + label + '</span>' +
        '<span class="heatmap-cell-score">' + Math.round(score) + '</span>' +
        '<span class="heatmap-cell-level">' + scoreLevel(score) + '</span>' +
      '</div>';
    }).join('');
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Auto-init: scan [data-riq-chart] elements on any page
   * (Delegates to RIQ_DASH if available, otherwise falls back to
   *  the standalone implementations above.)
   * ──────────────────────────────────────────────────────────────── */

  function autoInit() {
    document.querySelectorAll('[data-riq-chart]').forEach(function (el) {
      var type = el.dataset.riqChart;

      /* If dashboard.js is loaded, prefer its richer implementations */
      if (window.RIQ_DASH) {
        try {
          if (type === 'gauge') {
            RIQ_DASH.Charts.createGauge(el.id, el.dataset.score, { grade: el.dataset.grade });
          } else if (type === 'radar') {
            RIQ_DASH.Charts.createRadar(el.id, JSON.parse(el.dataset.labels || '[]'), JSON.parse(el.dataset.values || '[]'));
          } else if (type === 'donut') {
            RIQ_DASH.Charts.createSkillDonut(el.id, parseInt(el.dataset.present || 0), parseInt(el.dataset.missing || 0));
          } else if (type === 'history') {
            RIQ_DASH.Charts.createScoreHistory(el.id, JSON.parse(el.dataset.scores || '[]'), JSON.parse(el.dataset.labels || '[]'));
          } else if (type === 'breakdown') {
            RIQ_DASH.Charts.createBreakdownBars(el.id, JSON.parse(el.dataset.breakdown || '{}'));
          } else if (type === 'keywords') {
            RIQ_DASH.Charts.createKeywordBars(el.id, JSON.parse(el.dataset.density || '{}'));
          } else if (type === 'heatmap') {
            RIQ_DASH.Heatmap.render(el.id, JSON.parse(el.dataset.heatmap || '{}'));
          }
        } catch (err) {
          console.warn('[RIQ charts.js] dashboard.js init failed for #' + el.id + ':', err.message);
        }
        return;
      }

      /* Fallback standalone implementations */
      try {
        if (type === 'gauge') {
          createGaugeStandalone(el.id, el.dataset.score, el.dataset.grade);
        } else if (type === 'heatmap') {
          renderHeatmapStandalone(el.id, JSON.parse(el.dataset.heatmap || '{}'));
        }
      } catch (err) {
        console.warn('[RIQ charts.js] standalone init failed for #' + el.id + ':', err.message);
      }
    });
  }

  /* ──────────────────────────────────────────────────────────────── *
   * Theme change listener — re-render heatmaps and update charts
   * ──────────────────────────────────────────────────────────────── */

  var _observer = new MutationObserver(function (mutations) {
    mutations.forEach(function (m) {
      if (m.attributeName !== 'data-theme') return;

      /* Re-render heatmaps (pure CSS classes, no Chart.js) */
      document.querySelectorAll('[data-riq-chart="heatmap"]').forEach(function (el) {
        try {
          var data = JSON.parse(el.dataset.heatmap || '{}');
          if (window.RIQ_DASH) RIQ_DASH.Heatmap.render(el.id, data);
          else renderHeatmapStandalone(el.id, data);
        } catch (_) {}
      });

      /* If dashboard.js loaded, it handles charts via its own observer */
    });
  });
  _observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  /* ──────────────────────────────────────────────────────────────── *
   * Expose API for templates that use charts.js standalone
   * ──────────────────────────────────────────────────────────────── */

  window.RIQ_CHARTS = {
    createGauge:  createGaugeStandalone,
    renderHeatmap: renderHeatmapStandalone,
    scoreColor:   scoreColor,
    scoreLevel:   scoreLevel,
    isDark:       isDark,
    autoInit:     autoInit,
  };

  /* ──────────────────────────────────────────────────────────────── *
   * Boot
   * ──────────────────────────────────────────────────────────────── */

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', autoInit);
  } else {
    autoInit();   /* already ready */
  }

}());
