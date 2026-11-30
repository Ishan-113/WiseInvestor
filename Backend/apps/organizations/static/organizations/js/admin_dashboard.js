/* ==========================================================================
   Shared Fintech Dashboard Charts & Interactive Sidebar Helpers (Chart.js)
   ========================================================================== */
(function () {
  "use strict";

  var APP_ICON_MAP = {
    accounts: "bi-person-badge",
    auth: "bi-shield-lock",
    audit: "bi-journal-check",
    brokers: "bi-bank2",
    configuration: "bi-sliders",
    django_celery_beat: "bi-clock-history",
    executions: "bi-lightning-charge",
    instruments: "bi-currency-exchange",
    marketdata: "bi-graph-up",
    notifications: "bi-bell",
    orders: "bi-receipt",
    organizations: "bi-buildings",
    payments: "bi-credit-card",
    portfolio: "bi-briefcase",
    recommendations: "bi-stars",
    research: "bi-file-earmark-richtext",
    subscriptions: "bi-gem",
    token_blacklist: "bi-key",
    users: "bi-people"
  };

  document.addEventListener("DOMContentLoaded", function () {
    // Assign domain-relevant Bootstrap Icons to Django Admin app groups
    document.querySelectorAll(".wi-app-icon[data-app-icon]").forEach(function (el) {
      var label = el.getAttribute("data-app-icon");
      el.classList.add(APP_ICON_MAP[label] || "bi-folder2-open");
    });

    // Auto-expand the active sidebar group (or Organizations on portal pages)
    var activeRow = document.querySelector(".wi-nav-row.is-active");
    if (activeRow) {
      var activeCollapse = activeRow.closest(".wi-nav-collapse");
      if (activeCollapse) {
        activeCollapse.classList.add("show");
        var btn = document.querySelector('[data-bs-target="#' + activeCollapse.id + '"]');
        if (btn) {
          btn.classList.remove("collapsed");
          btn.setAttribute("aria-expanded", "true");
        }
      }
    } else if (window.location.pathname.indexOf("/superadmin") === 0 || window.location.pathname.indexOf("/org-admin") === 0) {
      var orgGroup = document.getElementById("wiNavGroup-organizations");
      if (orgGroup) {
        orgGroup.classList.add("show");
        var orgBtn = document.querySelector('[data-bs-target="#wiNavGroup-organizations"]');
        if (orgBtn) {
          orgBtn.classList.remove("collapsed");
          orgBtn.setAttribute("aria-expanded", "true");
        }
      }
    }

    // Sidebar toggle on desktop & mobile
    var toggleBtn = document.getElementById("wiSidebarToggle");
    var sidebar = document.getElementById("wiSidebar");
    if (toggleBtn && sidebar) {
      toggleBtn.addEventListener("click", function () {
        if (window.innerWidth < 992) {
          sidebar.classList.toggle("mobile-open");
        } else {
          sidebar.classList.toggle("collapsed");
        }
      });
    }

    // Topbar search mirrors sidebar filter
    var topSearch = document.getElementById("wiGlobalSearch");
    var navFilter = document.getElementById("nav-filter");
    if (topSearch && navFilter) {
      topSearch.addEventListener("input", function () {
        navFilter.value = topSearch.value;
        navFilter.dispatchEvent(new Event("input", { bubbles: true }));
      });
    }

    // Live filter for collapsible .wi-nav-group sections
    if (navFilter) {
      navFilter.addEventListener("input", function () {
        var term = navFilter.value.trim().toLowerCase();
        var groups = document.querySelectorAll(".wi-nav-group");
        groups.forEach(function (group) {
          var btn = group.querySelector(".wi-nav-group-btn");
          var collapse = group.querySelector(".wi-nav-collapse");
          var rows = group.querySelectorAll(".wi-nav-row");
          var groupTitle = btn ? btn.textContent.toLowerCase() : "";
          var titleMatches = term && groupTitle.indexOf(term) !== -1;
          var anyRowVisible = false;

          rows.forEach(function (row) {
            var match = !term || titleMatches || row.textContent.toLowerCase().indexOf(term) !== -1;
            row.style.display = match ? "" : "none";
            if (match) anyRowVisible = true;
          });

          group.style.display = (!term || anyRowVisible || titleMatches) ? "" : "none";

          if (collapse && btn) {
            if (term && (anyRowVisible || titleMatches)) {
              collapse.classList.add("show");
              btn.classList.remove("collapsed");
              btn.setAttribute("aria-expanded", "true");
            } else if (!term) {
              var hasActive = !!group.querySelector(".wi-nav-row.is-active");
              collapse.classList.toggle("show", hasActive);
              btn.classList.toggle("collapsed", !hasActive);
              btn.setAttribute("aria-expanded", hasActive ? "true" : "false");
            }
          }
        });
      });
    }
  });

  window.WiseInvestorCharts = {
    renderSparkline: function (canvasId, points, color) {
      var el = document.getElementById(canvasId);
      if (!el || typeof Chart === "undefined") return;
      new Chart(el.getContext("2d"), {
        type: "line",
        data: {
          labels: points.map(function (_, i) { return i + 1; }),
          datasets: [{
            data: points,
            borderColor: color,
            borderWidth: 2,
            pointRadius: 0,
            tension: 0.4,
            fill: false
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false }, tooltip: { enabled: false } },
          scales: { x: { display: false }, y: { display: false } }
        }
      });
    },

    renderAnalyticsLine: function (canvasId, seriesByRange) {
      var el = document.getElementById(canvasId);
      if (!el || typeof Chart === "undefined") return null;
      var initial = seriesByRange["30D"] || Object.values(seriesByRange)[0];
      var chart = new Chart(el.getContext("2d"), {
        type: "line",
        data: {
          labels: initial.labels,
          datasets: initial.datasets.map(function (ds) {
            return {
              label: ds.label,
              data: ds.data,
              borderColor: ds.color,
              backgroundColor: ds.color,
              borderWidth: 2.5,
              pointRadius: 3,
              pointHoverRadius: 5,
              tension: 0.35,
              fill: false
            };
          })
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: {
              position: "top",
              align: "end",
              labels: { usePointStyle: true, boxWidth: 8, padding: 16 }
            }
          },
          scales: {
            x: { grid: { display: false }, ticks: { color: "#64748b", font: { size: 12 } } },
            y: {
              beginAtZero: true,
              grid: { color: "#f1f5f9" },
              ticks: { color: "#64748b", font: { size: 12 }, precision: 0 }
            }
          }
        }
      });

      document.querySelectorAll("[data-wi-range]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var range = btn.getAttribute("data-wi-range");
          var next = seriesByRange[range];
          if (!next) return;
          document.querySelectorAll("[data-wi-range]").forEach(function (b) {
            b.classList.remove("btn-primary");
            b.classList.add("btn-outline-secondary");
          });
          btn.classList.remove("btn-outline-secondary");
          btn.classList.add("btn-primary");
          chart.data.labels = next.labels;
          chart.data.datasets.forEach(function (ds, idx) {
            if (next.datasets[idx]) ds.data = next.datasets[idx].data;
          });
          chart.update();
        });
      });

      return chart;
    },

    renderDoughnut: function (canvasId, labels, values, colors) {
      var el = document.getElementById(canvasId);
      if (!el || typeof Chart === "undefined") return null;
      return new Chart(el.getContext("2d"), {
        type: "doughnut",
        data: {
          labels: labels,
          datasets: [{
            data: values,
            backgroundColor: colors,
            borderWidth: 2,
            borderColor: "#ffffff",
            hoverOffset: 4
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "68%",
          plugins: {
            legend: {
              position: "bottom",
              labels: { usePointStyle: true, boxWidth: 8, padding: 14, color: "#334155" }
            }
          }
        }
      });
    }
  };
})();
