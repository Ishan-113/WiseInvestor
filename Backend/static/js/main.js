(function () {
  const THEME_KEY_PREFIX = "wi-theme-v2";
  const SIDEBAR_KEY = "wi-sidebar-collapsed";

  function getThemeStorageKey() {
    const userId = document.documentElement.getAttribute("data-user-id");
    return userId ? THEME_KEY_PREFIX + "-user-" + userId : THEME_KEY_PREFIX + "-anon";
  }

  function getCsrfToken() {
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function persistThemeToServer(theme) {
    const saveUrl = document.documentElement.getAttribute("data-theme-save-url");
    if (!saveUrl) return;
    const csrf = getCsrfToken();
    const headers = { "Content-Type": "application/json" };
    if (csrf) headers["X-CSRFToken"] = csrf;
    try {
      fetch(saveUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: headers,
        body: JSON.stringify({ theme: theme }),
      }).catch(function () {});
    } catch (e) {}
  }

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

  function applyTheme(theme, options) {
    const opts = options || {};
    const resolved = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", resolved);
    if (document.documentElement.hasAttribute("data-user-theme")) {
      document.documentElement.setAttribute("data-user-theme", resolved);
    }
    try {
      window.localStorage.setItem(getThemeStorageKey(), resolved);
    } catch (e) {
      // Ignore storage errors in restricted contexts
    }
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-label", resolved === "dark" ? "Switch to light theme" : "Switch to dark theme");
      btn.setAttribute("title", resolved === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme");
      btn.setAttribute("aria-pressed", resolved === "light" ? "true" : "false");
    });
    if (opts.persist) {
      persistThemeToServer(resolved);
    }
    window.dispatchEvent(new CustomEvent("wi:themechange", { detail: { theme: resolved } }));
  }

  window.WiseTheme = {
    getTheme: function () {
      return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
    },
    setTheme: function (theme, persist) {
      applyTheme(theme, { persist: persist !== false });
    },
    toggleTheme: function () {
      const next = this.getTheme() === "dark" ? "light" : "dark";
      applyTheme(next, { persist: true });
      return next;
    },
  };

  function closeAllDropdowns(except) {
    document.querySelectorAll("[data-dropdown].is-open").forEach(function (d) {
      if (d === except) return;
      d.classList.remove("is-open");
      const trig = d.querySelector("[data-dropdown-trigger]");
      if (trig) trig.setAttribute("aria-expanded", "false");
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    const shell = document.getElementById("wi-shell");
    const mobileBtn = document.getElementById("wi-mobile-menu");
    const backdrop = document.getElementById("wi-backdrop");
    let isMobileLayout = window.innerWidth <= 960;

    function updateMenuButton() {
      if (!shell || !mobileBtn) return;
      const isExpanded = isMobileLayout
        ? shell.classList.contains("is-mobile-open")
        : !shell.classList.contains("is-collapsed");
      mobileBtn.setAttribute("aria-expanded", isExpanded ? "true" : "false");
      mobileBtn.setAttribute("aria-label", isExpanded ? "Close navigation menu" : "Open navigation menu");
      mobileBtn.setAttribute("title", isExpanded ? "Close navigation menu" : "Open navigation menu");
    }

    function restoreDesktopSidebarState() {
      if (!shell) return;
      try {
        shell.classList.toggle("is-collapsed", window.localStorage.getItem(SIDEBAR_KEY) === "1");
      } catch (e) {
        shell.classList.remove("is-collapsed");
      }
    }

    // Initialize theme state (default: dark; server user preference takes precedence for authenticated users)
    const userTheme = document.documentElement.getAttribute("data-user-theme");
    let initialTheme = "dark";
    if (userTheme === "dark" || userTheme === "light") {
      initialTheme = userTheme;
    } else if (!document.documentElement.hasAttribute("data-user-id")) {
      const attrTheme = document.documentElement.getAttribute("data-theme");
      if (attrTheme === "dark" || attrTheme === "light") {
        initialTheme = attrTheme;
      }
    }
    applyTheme(initialTheme, { persist: false });

    // Delegate theme toggle and dropdown clicks so dynamically loaded elements also work
    document.addEventListener("click", function (event) {
      const toggleBtn = event.target.closest("[data-theme-toggle]");
      if (toggleBtn) {
        event.preventDefault();
        window.WiseTheme.toggleTheme();
        return;
      }

      const dropdownTrigger = event.target.closest("[data-dropdown-trigger]");
      if (dropdownTrigger) {
        event.stopPropagation();
        const dropdown = dropdownTrigger.closest("[data-dropdown]");
        if (!dropdown) return;
        const willOpen = !dropdown.classList.contains("is-open");
        closeAllDropdowns(dropdown);
        dropdown.classList.toggle("is-open", willOpen);
        dropdownTrigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
        return;
      }

      closeAllDropdowns(null);
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closeAllDropdowns(null);
        if (shell && shell.classList.contains("is-mobile-open")) {
          shell.classList.remove("is-mobile-open");
          updateMenuButton();
        }
      }
    });

    window.addEventListener("storage", function (event) {
      if (event.key === getThemeStorageKey() && (event.newValue === "dark" || event.newValue === "light")) {
        applyTheme(event.newValue, { persist: false });
      }
    });

    // Keep desktop collapse preference from constraining the mobile drawer.
    if (shell) {
      if (isMobileLayout) {
        shell.classList.remove("is-collapsed");
      } else {
        restoreDesktopSidebarState();
      }
      updateMenuButton();
    }

    if (mobileBtn && shell) {
      mobileBtn.addEventListener("click", function () {
        if (isMobileLayout) {
          shell.classList.toggle("is-mobile-open");
        } else {
          shell.classList.toggle("is-collapsed");
          try {
            window.localStorage.setItem(SIDEBAR_KEY, shell.classList.contains("is-collapsed") ? "1" : "0");
          } catch (e) {}
        }
        updateMenuButton();
      });
    }

    if (backdrop && shell) {
      backdrop.addEventListener("click", function () {
        shell.classList.remove("is-mobile-open");
        updateMenuButton();
      });
    }

    window.addEventListener("resize", function () {
      const mobileLayoutNow = window.innerWidth <= 960;
      if (!shell || mobileLayoutNow === isMobileLayout) return;
      isMobileLayout = mobileLayoutNow;
      shell.classList.remove("is-mobile-open");
      if (isMobileLayout) {
        shell.classList.remove("is-collapsed");
      } else {
        restoreDesktopSidebarState();
      }
      updateMenuButton();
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

    // Global live Status Overview refresh for any dashboard strip with data-refresh-url
    var statusStrips = document.querySelectorAll("[data-status-overview][data-refresh-url]");
    if (statusStrips.length) {
      var refreshAllStatusStrips = function () {
        if (document.hidden) return;
        statusStrips.forEach(function (strip) {
          var url = strip.getAttribute("data-refresh-url");
          if (!url) return;
          fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
            .then(function (res) { return res.ok ? res.json() : null; })
            .then(function (data) {
              if (!data || !Array.isArray(data.rec_status_breakdown)) return;
              var cardSection = strip.closest(".wi-glass-card");
              var totalBadge = cardSection ? cardSection.querySelector("#wi-total-calls-badge") : null;
              if (totalBadge && typeof data.recommendation_count === "number") {
                totalBadge.textContent = data.recommendation_count + " Total Calls";
              }
              data.rec_status_breakdown.forEach(function (item) {
                var card = strip.querySelector('[data-status-key="' + item.key + '"]');
                if (!card) return;
                var countEl = card.querySelector("[data-status-count]");
                if (countEl) countEl.textContent = String(item.count);
              });
            })
            .catch(function () {});
        });
      };
      document.addEventListener("visibilitychange", function () {
        if (!document.hidden) refreshAllStatusStrips();
      });
      window.addEventListener("focus", refreshAllStatusStrips);
      window.setInterval(refreshAllStatusStrips, 30000);
    }
  });
})();
