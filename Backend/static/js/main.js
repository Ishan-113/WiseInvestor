(function () {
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

  document.addEventListener("DOMContentLoaded", function () {
    const shell = document.getElementById("wi-shell");
    const collapseBtn = document.getElementById("wi-sidebar-collapse");
    const mobileBtn = document.getElementById("wi-mobile-menu");
    const backdrop = document.getElementById("wi-backdrop");

    if (collapseBtn && shell) {
      collapseBtn.addEventListener("click", function () {
        shell.classList.toggle("is-collapsed");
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
            showToast("Copied portal link: " + value);
          }).catch(function () {
            showToast("Portal URL ready: " + value);
          });
        } else {
          const input = document.createElement("input");
          input.value = value;
          document.body.appendChild(input);
          input.select();
          document.execCommand("copy");
          document.body.removeChild(input);
          showToast("Copied portal link: " + value);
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
