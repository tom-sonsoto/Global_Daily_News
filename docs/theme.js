/* Daily News theme boot: chạy trước CSS để tránh nháy Light/Dark khi tải trang. */
(function (global) {
  "use strict";

  var STORAGE_KEY = "theme";
  var CHOICES = ["system", "light", "dark"];
  var root = document.documentElement;

  function valid(value) {
    return CHOICES.indexOf(value) !== -1;
  }

  function readStored() {
    try {
      var saved = global.localStorage.getItem(STORAGE_KEY);
      return valid(saved) ? saved : "system";
    } catch (e) {
      return "system";
    }
  }

  function systemIsDark() {
    try {
      return !!(global.matchMedia && global.matchMedia("(prefers-color-scheme: dark)").matches);
    } catch (e) {
      return false;
    }
  }

  function resolve(preference) {
    if (preference === "system") return systemIsDark() ? "dark" : "light";
    return preference;
  }

  function apply(preference, persist) {
    preference = valid(preference) ? preference : "system";
    var resolved = resolve(preference);
    root.setAttribute("data-theme-preference", preference);
    root.setAttribute("data-theme", resolved);
    if (root.style) root.style.colorScheme = resolved;
    if (persist) {
      try { global.localStorage.setItem(STORAGE_KEY, preference); } catch (e) { /* trình duyệt chặn lưu trữ */ }
    }
    return { preference: preference, resolved: resolved };
  }

  function getPreference() {
    var current = root.getAttribute("data-theme-preference");
    return valid(current) ? current : readStored();
  }

  function cycle() {
    var current = getPreference();
    var next = current === "system" ? "light" : (current === "light" ? "dark" : "system");
    return apply(next, true);
  }

  function watchSystem() {
    if (!global.matchMedia) return;
    var query = global.matchMedia("(prefers-color-scheme: dark)");
    function onChange() {
      if (getPreference() === "system") apply("system", false);
    }
    if (query.addEventListener) query.addEventListener("change", onChange);
    else if (query.addListener) query.addListener(onChange);
  }

  // Áp dụng ngay trước khi stylesheet được dùng; không phụ thuộc vào DOM body.
  apply(readStored(), false);
  watchSystem();

  global.DailyNewsTheme = {
    getPreference: getPreference,
    resolve: resolve,
    apply: apply,
    cycle: cycle,
  };
})(window);
