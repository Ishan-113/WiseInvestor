(function () {
  const chartInstances = [];

  function getThemeColors() {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      text: isDark ? "#E6EDF3" : "#0F172A",
      muted: isDark ? "#9BA7B4" : "#5B687A",
      grid: isDark ? "rgba(148, 163, 184, 0.14)" : "rgba(148, 163, 184, 0.25)",
      surface: isDark ? "#161B22" : "#FFFFFF",
    };
  }

  function initWiseCharts() {
    if (typeof window.Chart === "undefined") return;

    while (chartInstances.length) {
      const old = chartInstances.pop();
      if (old && typeof old.destroy === "function") old.destroy();
    }

    const themeColors = getThemeColors();
    const palette = ["#2962FF", "#16A34A", "#D97706", "#E8533F", "#7C3AED", "#0EA5E9"];

    document.querySelectorAll("canvas[data-chart-id]").forEach(function (canvas) {
      const payloadId = canvas.getAttribute("data-chart-id");
      const dataEl = document.getElementById(payloadId);
      if (!dataEl) return;

      let config;
      try {
        config = JSON.parse(dataEl.textContent);
      } catch (err) {
        return;
      }

      const datasets = (config.datasets || []).map(function (ds, idx) {
        if (config.type === "doughnut" || config.type === "pie") {
          return Object.assign(
            {
              backgroundColor: ds.backgroundColor || palette,
              borderWidth: 2,
              borderColor: themeColors.surface,
            },
            ds
          );
        }
        const color = ds.borderColor || palette[idx % palette.length];
        return Object.assign(
          {
            borderColor: color,
            backgroundColor: ds.backgroundColor || "rgba(41, 98, 255, 0.14)",
            borderWidth: 2,
            tension: 0.35,
            fill: config.type === "line",
          },
          ds
        );
      });

      const instance = new window.Chart(canvas.getContext("2d"), {
        type: config.type || "line",
        data: {
          labels: config.labels || [],
          datasets: datasets,
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              position: "bottom",
              labels: { color: themeColors.text, boxWidth: 11, font: { size: 12 } },
            },
          },
          scales:
            config.type === "doughnut" || config.type === "pie"
              ? {}
              : {
                  x: { ticks: { color: themeColors.muted }, grid: { display: false } },
                  y: {
                    beginAtZero: true,
                    ticks: { color: themeColors.muted, precision: 0 },
                    grid: { color: themeColors.grid },
                  },
                },
        },
      });
      chartInstances.push(instance);
    });
  }

  document.addEventListener("DOMContentLoaded", initWiseCharts);
  window.addEventListener("wi:themechange", initWiseCharts);
})();
