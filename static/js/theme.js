(function () {
  const KEY = "theme"; // dark | light

  function apply(theme) {
    if (theme === "dark" || theme === "light") {
      document.documentElement.setAttribute("data-theme", theme);
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
  }

  function readStored() {
    try {
      const v = localStorage.getItem(KEY);
      return (v === "dark" || v === "light") ? v : null;
    } catch (e) {
      return null;
    }
  }

  function systemTheme() {
    try {
      return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches)
        ? "dark"
        : "light";
    } catch (e) {
      return "light";
    }
  }

  window.setTheme = function (theme) {
    if (theme !== "dark" && theme !== "light") {
      try { localStorage.removeItem(KEY); } catch (e) {}
      apply(null);
      return;
    }
    try { localStorage.setItem(KEY, theme); } catch (e) {}
    apply(theme);
  };

  window.getTheme = function () {
    return document.documentElement.getAttribute("data-theme") || readStored() || systemTheme();
  };

  window.toggleTheme = function () {
    const cur = readStored() || document.documentElement.getAttribute("data-theme") || systemTheme();
    window.setTheme(cur === "dark" ? "light" : "dark");
  };

  window.syncThemeToggle = function (checkboxEl) {
    if (!checkboxEl) return;
    const updateUI = function () {
      const cur = readStored() || systemTheme();
      checkboxEl.checked = (cur === "dark");
    };
    updateUI();
    checkboxEl.addEventListener("change", function () {
      window.setTheme(checkboxEl.checked ? "dark" : "light");
    });
  };

  // aplica escolha salva ao carregar
  apply(readStored());
})();
