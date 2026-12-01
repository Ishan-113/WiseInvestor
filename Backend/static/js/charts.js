(function () {
  function initWiseCharts() {
    if (typeof window.Chart === "undefined") return;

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

      const palette = ["#2563EB", "#16A34A", "#D97706", "#DC2626", "#7C3AED", "#0EA5E9"];
      const datasets = (config.datasets || []).map(function (ds, idx) {
        if (config.type === "doughnut" || config.type === "pie") {
          return Object.assign(
            {
              backgroundColor: ds.backgroundColor || palette,
              borderWidth: 2,
              borderColor: "#FFFFFF",
            },
            ds
          );
        }
        const color = ds.borderColor || palette[idx % palette.length];
        return Object.assign(
          {
            borderColor: color,
            backgroundColor: ds.backgroundColor || "rgba(37, 99, 235, 0.14)",
            borderWidth: 2,
            tension: 0.35,
            fill: config.type === "line",
          },
          ds
        );
      });

      new window.Chart(canvas.getContext("2d"), {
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
              labels: { color: "#0F172A", boxWidth: 12 },
            },
          },
          scales:
            config.type === "doughnut" || config.type === "pie"
              ? {}
              : {
                  x: { ticks: { color: "#64748B" }, grid: { display: false } },
                  y: {
                    beginAtZero: true,
                    ticks: { color: "#64748B", precision: 0 },
                    grid: { color: "rgba(203, 213, 225, 0.45)" },
                  },
                },
        },
      });
    });
  }

  document.addEventListener("DOMContentLoaded", initWiseCharts);
})();
