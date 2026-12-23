/* Daily News — Market Clock
 * Vanilla JS, không phụ thuộc React/Tailwind. Component đọc config thị trường
 * được index.html truyền vào; không gọi mạng và không dựng lại DOM mỗi giây.
 */
(function (global) {
  "use strict";

  var UTC_ZONE = "UTC";
  var DEFAULT_MARKETS = {
    uae: {
      id: "uae",
      timeZone: "Asia/Dubai",
      utcOffset: "GMT+4",
      flag: "assets/flags/ae.svg",
      label: { en: "UAE", vi: "UAE" },
      clockCity: { en: "Dubai", vi: "Dubai" }
    },
    vn: {
      id: "vn",
      timeZone: "Asia/Ho_Chi_Minh",
      utcOffset: "GMT+7",
      flag: "assets/flags/vn.svg",
      label: { en: "Vietnam", vi: "Việt Nam" },
      clockCity: { en: "Ho Chi Minh City", vi: "TP. Hồ Chí Minh" }
    }
  };

  var context = { market: DEFAULT_MARKETS.uae, lang: "en" };
  var root = null;
  var timer = null;
  var formatterCache = Object.create(null);

  function localized(value, lang) {
    if (!value) return "";
    if (typeof value === "string") return value;
    return value[lang] || value.en || value.vi || "";
  }

  function resolveMarket(input) {
    var id = input && input.id ? input.id : "uae";
    var fallback = DEFAULT_MARKETS[id] || DEFAULT_MARKETS.uae;
    var market = {};
    Object.keys(fallback).forEach(function (key) { market[key] = fallback[key]; });
    if (input) Object.keys(input).forEach(function (key) { market[key] = input[key]; });
    // Các trường này có fallback để config thị trường cũ vẫn hoạt động.
    market.timeZone = (input && input.timeZone) || fallback.timeZone;
    market.utcOffset = (input && input.utcOffset) || fallback.utcOffset;
    market.flag = (input && input.flag) || fallback.flag;
    market.label = (input && input.label) || fallback.label;
    market.clockCity = (input && input.clockCity) || fallback.clockCity;
    return market;
  }

  function localeFor(lang) {
    return lang === "vi" ? "vi-VN" : "en-GB";
  }

  function formatter(lang, zone, kind) {
    var key = lang + "|" + zone + "|" + kind;
    if (!formatterCache[key]) {
      var options = kind === "time" ? {
        timeZone: zone,
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hourCycle: "h23"
      } : {
        timeZone: zone,
        weekday: lang === "vi" ? "long" : "short",
        day: "2-digit",
        month: lang === "vi" ? "2-digit" : "short",
        year: "numeric"
      };
      formatterCache[key] = new global.Intl.DateTimeFormat(localeFor(lang), options);
    }
    return formatterCache[key];
  }

  function pad2(value) {
    return ("0" + value).slice(-2);
  }

  function formatTime(date, zone, lang) {
    var fmt = formatter(lang, zone, "time");
    if (fmt.formatToParts) {
      var values = {};
      fmt.formatToParts(date).forEach(function (part) {
        if (part.type === "hour" || part.type === "minute" || part.type === "second") {
          values[part.type] = part.value;
        }
      });
      if (values.hour && values.minute && values.second) {
        // h23 tránh dạng 24:00:00 ở một số ICU/locale.
        if (values.hour === "24") values.hour = "00";
        return pad2(values.hour) + ":" + pad2(values.minute) + ":" + pad2(values.second);
      }
    }
    // Fallback cho trình duyệt rất cũ; VI/EN đều dùng dấu : trong giờ.
    var match = fmt.format(date).match(/(\d{1,2}):(\d{2}):(\d{2})/);
    return match ? pad2(match[1]) + ":" + match[2] + ":" + match[3] : fmt.format(date);
  }

  function formatDate(date, zone, lang) {
    return formatter(lang, zone, "date").format(date);
  }

  function snapshot(nextContext, now) {
    var lang = nextContext && nextContext.lang === "vi" ? "vi" : "en";
    var market = resolveMarket(nextContext && nextContext.market);
    var zone = market.timeZone || DEFAULT_MARKETS.uae.timeZone;
    var label = localized(market.label, lang) || market.id;
    var city = localized(market.clockCity, lang);
    var marketName = city ? label + " · " + city : label;
    var date = now || new Date();
    return {
      lang: lang,
      marketId: market.id,
      marketName: marketName,
      marketOffset: market.utcOffset || "",
      flag: market.flag || "",
      timeZone: zone,
      localTime: formatTime(date, zone, lang),
      localDate: formatDate(date, zone, lang),
      utcLabel: "UTC · GMT+0",
      utcTime: formatTime(date, UTC_ZONE, lang),
      utcDate: formatDate(date, UTC_ZONE, lang),
      liveLabel: lang === "vi" ? "TRỰC TIẾP" : "LIVE",
      ariaLabel: lang === "vi"
        ? "Đồng hồ thị trường " + marketName + " và UTC"
        : marketName + " and UTC market clocks",
      iso: date.toISOString()
    };
  }

  function element(name) {
    return root && root.querySelector ? root.querySelector('[data-clock="' + name + '"]') : null;
  }

  function setText(name, value) {
    var el = element(name);
    if (el && el.textContent !== value) el.textContent = value;
  }

  function setAttribute(name, key, value) {
    var el = element(name);
    if (el && el.getAttribute(key) !== value) el.setAttribute(key, value);
  }

  function render(now) {
    var snap = snapshot(context, now || new Date());
    if (!root) return snap;
    root.hidden = false;
    if (root.getAttribute("aria-label") !== snap.ariaLabel) {
      root.setAttribute("aria-label", snap.ariaLabel);
    }
    setText("market", snap.marketName);
    setText("offset", snap.marketOffset);
    setText("live", snap.liveLabel);
    setText("local-time", snap.localTime);
    setText("local-date", snap.localDate);
    setText("utc-label", snap.utcLabel);
    setText("utc-time", snap.utcTime);
    setText("utc-date", snap.utcDate);
    setAttribute("flag", "src", snap.flag);
    setAttribute("local-time", "datetime", snap.iso);
    setAttribute("utc-time", "datetime", snap.iso);
    return snap;
  }

  function tick() {
    render(new Date());
  }

  function startTimer() {
    if (timer !== null || typeof global.setInterval !== "function") return;
    // Chỉ ghi text khi giá trị đổi; tabular-nums giữ chiều rộng không nhảy.
    timer = global.setInterval(tick, 1000);
  }

  function stopTimer() {
    if (timer === null) return;
    if (typeof global.clearInterval === "function") global.clearInterval(timer);
    timer = null;
  }

  function init() {
    if (typeof document === "undefined") return api;
    root = document.getElementById("market-clock");
    if (!root) return api;
    render(new Date());
    startTimer();
    return api;
  }

  function update(nextContext, now) {
    if (nextContext) {
      if (Object.prototype.hasOwnProperty.call(nextContext, "market")) context.market = nextContext.market;
      if (nextContext.lang) context.lang = nextContext.lang === "vi" ? "vi" : "en";
    }
    var snap = render(now || new Date());
    // Cho phép update trước init khi ứng dụng route sớm hơn DOMContentLoaded.
    if (root && timer === null) startTimer();
    return snap;
  }

  function destroy() {
    stopTimer();
    root = null;
  }

  var api = {
    init: init,
    update: update,
    render: render,
    snapshot: snapshot,
    destroy: destroy
  };
  global.DailyNewsMarketClock = api;

  // Script được đặt sau markup trong index.html; nhánh DOMContentLoaded giữ
  // component reusable nếu sau này được đưa lên <head>.
  if (typeof document !== "undefined") {
    if (document.readyState === "loading" && !document.getElementById("market-clock")) {
      document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
      init();
    }
  }
})(typeof window !== "undefined" ? window : globalThis);
