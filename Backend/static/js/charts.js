(function () {
  const chartInstances = [];

  function getThemeColors() {
    const styles = getComputedStyle(document.documentElement);
    const read = (name, fallback) => styles.getPropertyValue("--wi-" + name).trim() || fallback;
    const primary = read("primary", "#006B60");
    const soft = read("primary-soft", "rgba(0, 107, 96, 0.14)");
    return {
      text: read("text-primary", "#172522"),
      muted: read("text-secondary", "#526761"),
      grid: read("border-subtle", "#D9E5DF"),
      surface: read("surface", "#FFFFFF"),
      soft,
      tones: {
        primary, success: read("success", "#13763C"),
        danger: read("danger", "#DC2626"), warning: read("warning", "#965800"),
      },
      fills: { primary: soft, success: read("success-soft", soft) },
    };
  }

  function initWiseCharts() {
    if (typeof window.Chart === "undefined") return;

    while (chartInstances.length) {
      const old = chartInstances.pop();
      if (old && typeof old.destroy === "function") old.destroy();
    }

    const themeColors = getThemeColors();
    const { tones, fills, soft } = themeColors;
    const palette = [tones.primary, tones.success, tones.warning, tones.danger, "#8B65AA"];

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

      const datasets = (config.datasets || []).map(function ({ tone, tones: segments, ...ds }, idx) {
        if (config.type === "doughnut" || config.type === "pie") {
          return Object.assign(
            {
              backgroundColor: segments ? segments.map((name) => tones[name] || tones.primary) : palette,
              borderWidth: 2,
              borderColor: themeColors.surface,
            },
            ds
          );
        }
        const color = tones[tone] || palette[idx % palette.length];
        return Object.assign(
          {
            borderColor: color,
            backgroundColor: fills[tone] || soft,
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
