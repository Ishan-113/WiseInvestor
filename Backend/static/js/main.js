(function () {
  const THEME_KEY = "wi-theme";
  const SIDEBAR_KEY = "wi-sidebar-collapsed";

  function showToast(message) {
    let toast = document.getElementById("wi-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "wi-toast";
      toast.className = "wi-toast";
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add("is-visible");
    window.clearTimeout(toast._hideTimer);
    toast._hideTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
    }, 2400);
  }

  function applyTheme(theme) {
    const resolved = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", resolved);
    try {
      window.localStorage.setItem(THEME_KEY, resolved);
    } catch (e) {
      // Ignore storage errors in restricted contexts
    }
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-label", resolved === "dark" ? "Switch to light theme" : "Switch to dark theme");
      btn.setAttribute("title", resolved === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme");
    });
    window.dispatchEvent(new CustomEvent("wi:themechange", { detail: { theme: resolved } }));
  }

  document.addEventListener("DOMContentLoaded", function () {
    const shell = document.getElementById("wi-shell");
    const collapseBtn = document.getElementById("wi-sidebar-collapse");
    const mobileBtn = document.getElementById("wi-mobile-menu");
    const backdrop = document.getElementById("wi-backdrop");

    // Initialize theme state
    let initialTheme = document.documentElement.getAttribute("data-theme") || "light";
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      if (saved === "dark" || saved === "light") {
        initialTheme = saved;
      }
    } catch (e) {}
    applyTheme(initialTheme);

    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
        applyTheme(current === "dark" ? "light" : "dark");
      });
    });

    // Restore sidebar collapse state
    if (shell) {
      try {
        if (window.localStorage.getItem(SIDEBAR_KEY) === "1") {
          shell.classList.add("is-collapsed");
        }
      } catch (e) {}
    }

    if (collapseBtn && shell) {
      collapseBtn.addEventListener("click", function () {
        shell.classList.toggle("is-collapsed");
        try {
          window.localStorage.setItem(SIDEBAR_KEY, shell.classList.contains("is-collapsed") ? "1" : "0");
        } catch (e) {}
      });
    }

    if (mobileBtn && shell) {
      mobileBtn.addEventListener("click", function () {
        shell.classList.toggle("is-mobile-open");
      });
    }

    if (backdrop && shell) {
      backdrop.addEventListener("click", function () {
        shell.classList.remove("is-mobile-open");
      });
    }

    document.querySelectorAll("[data-dropdown]").forEach(function (dropdown) {
      const trigger = dropdown.querySelector("[data-dropdown-trigger]");
      if (!trigger) return;
      trigger.addEventListener("click", function (event) {
        event.stopPropagation();
        dropdown.classList.toggle("is-open");
      });
    });

    document.addEventListener("click", function () {
      document.querySelectorAll("[data-dropdown].is-open").forEach(function (d) {
        d.classList.remove("is-open");
      });
    });

    document.querySelectorAll("[data-copy-text], [data-copy-target]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        let value = btn.getAttribute("data-copy-text") || "";
        const targetId = btn.getAttribute("data-copy-target");
        if (!value && targetId) {
          const target = document.getElementById(targetId);
          if (target) value = target.value || target.textContent || "";
        }
        if (!value) return;

        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(value).then(function () {
            showToast("Copied to clipboard: " + value);
          }).catch(function () {
            showToast("Ready: " + value);
          });
        } else {
          const input = document.createElement("input");
          input.value = value;
          document.body.appendChild(input);
          input.select();
          document.execCommand("copy");
          document.body.removeChild(input);
          showToast("Copied to clipboard: " + value);
        }
      });
    });

    document.querySelectorAll("form[data-loading]").forEach(function (form) {
      form.addEventListener("submit", function () {
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn && !submitBtn.disabled) {
          submitBtn.disabled = true;
          submitBtn.dataset.originalText = submitBtn.textContent;
          submitBtn.textContent = "Processing...";
        }
      });
    });
  });
})();
