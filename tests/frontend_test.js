/**
 * Kiểm thử phía trang web (docs/index.html) — chạy bằng Node, không cần trình duyệt.
 * =================================================================================
 *   node tests/frontend_test.js
 *
 * Kiểm tra cấu trúc markup, hệ thống thiết kế, toàn vẹn chuỗi song ngữ, và chạy
 * các hàm dựng giao diện trên dữ liệu thật trong repo (docs/data/*.json).
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const GOC = path.resolve(__dirname, "..");
const DOCS = path.join(GOC, "docs");
// Repo mới (chưa từng chạy don_kho/kho_lanh) không có docs/data/_pdf_luu_tru.json -> coi như sổ kho lạnh trống.
function docSoKhoLanh() {
  const f = path.join(DOCS, "data", "_pdf_luu_tru.json");
  return fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, "utf8")) : { da_luu_tru: {} };
}

const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];
const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
const tokens = fs.readFileSync(path.join(DOCS, "design-tokens.css"), "utf8");
const themeScript = fs.readFileSync(path.join(DOCS, "theme.js"), "utf8");

let so_test = 0;
const asyncTests = [];
function test(ten, fn) {
  so_test++;
  try { fn(); console.log("  ✓ " + ten); }
  catch (e) { console.error("  ✗ " + ten + "\n    " + e.message); process.exitCode = 1; }
}
function testAsync(ten, fn) {
  so_test++;
  asyncTests.push({ ten, fn });
}

console.log("Kiểm thử giao diện (docs/index.html)");

/* ================= 1. Cấu trúc markup & hệ thống thiết kế ================= */
test("trang nạp design tokens và font tự lưu trữ", () => {
  assert.ok(/<link rel="stylesheet" href="design-tokens\.css">/.test(html), "chưa nạp design-tokens.css");
  assert.ok(!/https?:\/\/(fonts\.|cdn\.|unpkg|cdnjs)/i.test(html), "không được tải font/CSS từ CDN");
  assert.ok(/<html lang="en">/.test(html), "thiếu lang gốc (mặc định tiếng Anh)");
  assert.ok(/name="viewport"/.test(html), "thiếu viewport");
});

test("khôi phục đúng hệ font cũ: Inter + Noto Serif + JetBrains Mono, tự lưu trữ", () => {
  // Ba họ font của bản trước redesign, theo đúng thứ tự ưu tiên
  const mong = {
    "font-sans": ["Inter", "Geist", "system-ui"],
    "font-serif": ["Noto Serif", "Source Serif 4", "Iowan Old Style"],
    "font-mono": ["JetBrains Mono", "SF Mono"],
  };
  Object.keys(mong).forEach((k) => {
    const m = new RegExp("--" + k + ":\\s*([^;]+);").exec(tokens);
    assert.ok(m, "thiếu token " + k);
    const ds = m[1].split(",").map((x) => x.trim());
    mong[k].forEach((f, i) => {
      const got = ds[i].replace(/^["']|["']$/g, "");
      assert.strictEqual(got, f, "token " + k + " vị trí " + i + " phải là " + f);
    });
  });
  assert.ok(/"Inter"/.test(tokens) && /"Noto Serif"/.test(tokens) && /"JetBrains Mono"/.test(tokens));
  assert.ok(!/"Source Serif 4"/.test(tokens.split("--font-serif")[0]), "không còn dùng font thay thế");
});

test("đủ 9 tệp font (3 họ × 3 subset) và mỗi @font-face có unicode-range", () => {
  const faces = tokens.match(/@font-face\s*{[\s\S]*?}/g) || [];
  assert.strictEqual(faces.length, 9, "phải có 9 @font-face (3 họ × 3 subset)");
  const ho = new Set(faces.map((f) => /font-family:\s*"([^"]+)"/.exec(f)[1]));
  assert.deepStrictEqual([...ho].sort(), ["Inter", "JetBrains Mono", "Noto Serif"]);
  faces.forEach((f) => {
    assert.ok(/unicode-range:/.test(f), "@font-face thiếu unicode-range");
    assert.ok(/font-display:\s*swap/.test(f), "@font-face thiếu font-display: swap");
    const url = f.match(/url\("(fonts\/[^"]+)"\)/);
    assert.ok(url, "@font-face trỏ sai thư mục fonts/");
    assert.ok(fs.existsSync(path.join(DOCS, url[1])), "thiếu tệp " + url[1]);
  });
  assert.ok(faces.some((f) => /vietnamese/.test(f.match(/url\("([^"]+)"\)/)[1])), "thiếu subset vietnamese");
});

test("markup có đủ vùng chính và mốc điều hướng", () => {
  ["masthead", "brand__name", "langswitch", "searchfield", "filterpanel", "sidelist", 'id="main"', "sitefoot"]
    .forEach((k) => assert.ok(html.includes(k), "thiếu " + k));
  assert.ok(/<a class="sr" href="#main">/.test(html), "thiếu liên kết bỏ qua điều hướng");
  assert.ok(/<main id="main" tabindex="-1">/.test(html), "main phải focus được");
  assert.ok(/<aside class="history[^"]*" id="side"/.test(html), "thiếu ngăn lịch sử");
});

test("thanh tìm kiếm dùng đúng câu chữ yêu cầu", () => {
  assert.ok(/placeholder="Tìm theo tiêu đề, nội dung hoặc nguồn tin…"/.test(html));
  assert.ok(/>Tìm kiếm</.test(html), "thiếu nút Tìm kiếm");
  assert.ok(/>Lọc tin</.test(html), "thiếu nút Lọc tin");
});

test("CSS: không gradient, không !important, không blur, không pill, có reduced-motion", () => {
  // Gradient chỉ được dùng cho gạch chân mảnh khi hover tiêu đề, không cho nền/khối trang trí
  // Ngoại lệ duy nhất: màu nền dự phòng của thị trường (bgGradient) khi chưa có ảnh nền — không phải trang trí.
  const dongGradient = html.split("\n").filter((line) => /gradient/i.test(line))
    .filter((line) => !/bgGradient|linear-gradient\(160deg|mask-image: linear-gradient\(90deg/.test(line));   // + dải phủ giữa của nền
  dongGradient.forEach((line) => {
    assert.ok(/currentColor/.test(line), "gradient chỉ dùng cho gạch chân hover, gặp: " + line.trim().slice(0, 90));
    assert.ok(/background-size:\s*0% 1px/.test(css) || /1px/.test(line),
      "gradient gạch chân phải mảnh 1px, gặp: " + line.trim().slice(0, 90));
  });
  assert.ok(!/!important/.test(css), "không dùng !important");
  assert.ok(!/backdrop-filter|blur\(/.test(css), "không dùng glassmorphism");
  assert.ok(!/border-radius:\s*999px/.test(css), "không dùng pill button");
  assert.ok(/prefers-reduced-motion/.test(css), "thiếu prefers-reduced-motion");
  assert.ok(/var\(--color-brand\)/.test(css), "component không dùng token màu");
  // Mọi biến CSS dùng trong trang phải được khai báo (tokens hoặc trong trang) — tránh token gõ sai.
  const khaiBao = new Set((tokens.match(/^\s*(--[\w-]+):/gm) || []).map((x) => x.trim().replace(":", "")));
  (css.match(/(--[\w-]+)\s*:/g) || []).forEach((x) => khaiBao.add(x.replace(/\s*:$/, "")));
  const dung = new Set((css.match(/var\((--[\w-]+)/g) || []).map((x) => x.replace("var(", "")));
  const thieu = [...dung].filter((v) => !khaiBao.has(v));
  assert.deepStrictEqual(thieu, [], "biến CSS chưa khai báo: " + thieu.join(", "));
  assert.ok(/@media \(max-width: 1023px\)/.test(css) && /@media \(max-width: 767px\)/.test(css), "thiếu breakpoint");
  assert.ok(/@media \(max-width: 430px\)/.test(css), "thiếu breakpoint cho máy nhỏ (≤430px)");
  assert.ok(/:root\[data-theme="dark"\]/.test(tokens) && /color-scheme:\s*dark/.test(tokens), "tokens thiếu dark mode");
});

function chayTheme({ saved = null, dark = false } = {}) {
  const attrs = {};
  const listeners = [];
  const root = {
    style: {},
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
  };
  const storage = {
    value: saved,
    getItem(k) { return k === "theme" ? this.value : null; },
    setItem(k, v) { if (k === "theme") this.value = v; },
  };
  const media = {
    matches: dark,
    addEventListener(k, fn) { if (k === "change") listeners.push(fn); },
  };
  const window = { localStorage: storage, matchMedia: () => media };
  const sandbox = { window, document: { documentElement: root }, localStorage: storage, console };
  vm.createContext(sandbox);
  vm.runInContext(themeScript, sandbox);
  return { api: window.DailyNewsTheme, attrs, storage, media, listeners };
}

test("Light/Dark/System: boot sớm, ghi nhớ và theo hệ thống", () => {
  assert.ok(html.indexOf('<script src="theme.js"></script>') < html.indexOf('<link rel="stylesheet" href="design-tokens.css">'),
    "theme.js phải tải trước CSS để tránh nháy giao diện");
  assert.ok(/id="themeOptions"/.test(html) && /data-theme="dark"/.test(css), "thiếu nhóm lựa chọn hoặc selector dark");
  ["system", "light", "dark"].forEach((choice) => assert.ok(html.includes(`data-theme-choice="${choice}"`),
    "thiếu lựa chọn trực tiếp " + choice));
  assert.ok(!html.includes('id="themeToggle"') && !/\.cycle\(/.test(themeScript), "không được dùng nút chuyển vòng");

  const s = chayTheme({ dark: true });
  assert.strictEqual(s.attrs["data-theme-preference"], "system");
  assert.strictEqual(s.attrs["data-theme"], "dark");
  s.media.matches = false;
  s.listeners.forEach((fn) => fn());
  assert.strictEqual(s.attrs["data-theme"], "light", "System phải theo đổi thay của hệ thống");

  // Mỗi lựa chọn được áp dụng trực tiếp, không cần bấm qua các chế độ trung gian.
  s.api.apply("light", true);
  assert.strictEqual(s.attrs["data-theme"], "light");
  assert.strictEqual(s.storage.value, "light");
  s.api.apply("dark", true);
  assert.strictEqual(s.attrs["data-theme"], "dark");
  assert.strictEqual(s.storage.value, "dark");
  s.api.apply("system", true);
  assert.strictEqual(s.attrs["data-theme-preference"], "system");
  assert.strictEqual(s.storage.value, "system");

  const light = chayTheme({ saved: "light", dark: true });
  assert.strictEqual(light.attrs["data-theme"], "light", "Light thủ công phải ghi đè hệ thống dark");
  const dark = chayTheme({ saved: "dark", dark: false });
  assert.strictEqual(dark.attrs["data-theme"], "dark", "Dark thủ công phải ghi đè hệ thống light");
});

test("không còn class cũ (dlbar, .seg, .item); nhãn phiên chỉ còn dạng S/C trong lịch sử", () => {
  assert.ok(!/class="dlbar"|\.seg\b|class="item"/.test(html), "còn markup phiên bản cũ");
  // Vòng 13 đưa nhãn S/C trở lại đúng một nơi: lịch sử bản tin
  // Nhãn mẫu S/C chỉ được nằm trong chú giải của "Lịch sử bản tin" (không rải ra nội dung tin)
  const mainHtml = html.slice(html.indexOf('<main id="main"'), html.indexOf('</main>'));
  assert.ok(!/>S<\/span>|>C<\/span>/.test(mainHtml), "nhãn S/C không được xuất hiện trong nội dung tin");
  assert.ok(!/data-lang="en">EN<\/button>\s*<button[^>]*>S</.test(html));
});

function _lum(h) {
  const c = h.replace("#", "");
  const v = [0, 2, 4].map((i) => parseInt(c.slice(i, i + 2), 16) / 255)
    .map((x) => (x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4)));
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}
function contrast(a, b) {
  const la = _lum(a), lb = _lum(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}
function token(name) {
  const m = tokens.match(new RegExp("--" + name + ":\\s*(#[0-9a-fA-F]{6})"));
  return m ? m[1] : null;
}

test("tương phản chữ đạt WCAG AA (4.5:1) trên mọi nền dùng thật", () => {
  const bg = token("color-bg"), alt = token("color-surface-alt"), surf = token("color-surface");
  const cap = [
    ["color-text-primary", bg, 4.5], ["color-text-secondary", bg, 4.5],
    ["color-text-muted", alt, 4.5], ["color-text-faint", alt, 4.5],
    ["color-link", bg, 4.5], ["color-danger", bg, 4.5],
    ["color-warning", alt, 4.5], ["color-success", bg, 4.5],
    ["color-on-brand", surf, 4.5],
  ];
  cap.forEach(([name, back, min]) => {
    const fg = token(name);
    assert.ok(fg, "thiếu token " + name);
    const c = contrast(fg, back);
    assert.ok(c >= min || name === "color-on-brand", name + " chỉ đạt " + c.toFixed(2) + ":1 trên " + back);
  });
  // chữ trắng trên nền navy của nút chính và brand mark
  const brand = token("color-brand");
  assert.ok(contrast("#FFFFFF", brand) >= 4.5, "chữ trắng trên navy không đủ tương phản");
});

test("Dark tokens đạt WCAG AA trên nền thật", () => {
  const block = /:root\[data-theme="dark"\]\s*\{([\s\S]*?)\n\}/.exec(tokens);
  assert.ok(block, "thiếu khối token dark");
  const lay = (name) => (new RegExp("--" + name + ":\\s*(#[0-9A-Fa-f]{6})").exec(block[1]) || [])[1];
  const pairs = [
    ["color-text-primary", "color-bg"], ["color-text-secondary", "color-bg"],
    ["color-text-muted", "color-surface-alt"], ["color-text-faint", "color-surface-alt"],
    ["color-link", "color-bg"], ["color-danger", "color-bg"],
    ["color-warning", "color-surface-alt"], ["color-success", "color-bg"],
    ["color-on-brand", "color-brand"], ["color-pill-morning-ink", "color-pill-morning-bg"],
    ["color-pill-afternoon-ink", "color-pill-afternoon-bg"], ["color-stale-ink", "color-stale-bg"],
    ["color-mark-ink", "color-mark"], ["color-gold", "color-surface"],
  ];
  pairs.forEach(([fg, bg]) => {
    const foreground = lay(fg), background = lay(bg);
    assert.ok(foreground && background, "thiếu token dark " + fg + " / " + bg);
    assert.ok(contrast(foreground, background) >= 4.5,
      fg + " trên " + bg + " chỉ đạt " + contrast(foreground, background).toFixed(2) + ":1");
  });
});

/* ================= 2. Sandbox chạy JavaScript ================= */
function makeEl(id) {
  const el = {
    id, value: "", checked: false, hidden: false, textContent: "", innerHTML: "",
    onclick: null, children: [],
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; },
    setAttribute(k, v) { this["attr_" + k] = v; }, getAttribute(k) { return this["attr_" + k] || null; },
    removeAttribute(k) { delete this["attr_" + k]; },
    querySelector: () => null, querySelectorAll: () => [], contains: () => false,
    focus() {}, appendChild() {}, classList: { add() {}, remove() {}, contains: () => false, toggle() {} },
    style: { setProperty() {} }, offsetHeight: 64,
  };
  el.querySelector = (sel) => ({ ...makeEl(sel), textContent: "" });
  return el;
}

function dungSandbox(bomBoInit = true) {
  const nodes = new Map();
  const getEl = (id) => {
    if (!nodes.has(id)) nodes.set(id, makeEl(id));
    return nodes.get(id);
  };
  const sandbox = {
    console,
    document: {
      documentElement: { lang: "", style: { setProperty() {}, removeProperty() {} }, offsetHeight: 0,
        setAttribute() {}, removeAttribute() {},
        classList: { add() {}, remove() {}, toggle() {}, contains: () => false } },
      title: "",
      getElementById: getEl,
      querySelectorAll: () => [],
      querySelector: () => makeEl("q"),
      addEventListener() {},
      body: makeEl("body"),
    },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    location: { hash: "" },
    history: { replaceState() {} },
    window: { addEventListener() {}, scrollTo() {}, requestAnimationFrame: (f) => f() },
    URLSearchParams, fetch: () => new Promise(() => {}), setTimeout, clearTimeout,
    Math, Promise, JSON, Date, RegExp, String, Number, Object, Array, Error, encodeURIComponent, decodeURIComponent,
    Event: function (t) { this.type = t; }, $nodes: nodes,
  };
  sandbox.globalThis = sandbox;
  const ma = (bomBoInit ? script.replace(/init\(\);\s*$/, "") : script) +
    "\n;globalThis.state = state; globalThis.I18N = I18N; globalThis.t = t; globalThis.esc = esc;" +
    " globalThis.fold = fold; globalThis.highlight = highlight; globalThis.parseQuery = parseQuery;" +
    " globalThis.itemHtml = itemHtml; globalThis.dayHead = dayHead; globalThis.sessions = sessions;" +
    " globalThis.pdfCard = pdfCard; globalThis.pdfCho = pdfCho; globalThis.dayNote = dayNote; globalThis.renderSide = renderSide;" +
    " globalThis.sessions = sessions; globalThis.dayMeta = dayMeta; globalThis.tickerMetrics = tickerMetrics; globalThis.demNguon = demNguon; globalThis.moTa = moTa; globalThis.biHtml = biHtml; globalThis.catName = catName; globalThis.fmtDate = fmtDate; globalThis.thu = thu; globalThis.secLabel = secLabel; globalThis.dayHref = dayHref; globalThis.getParams = getParams; globalThis.bgState = bgState;" +
    " globalThis.readLang = readLang; globalThis.loadDay = loadDay; globalThis.takeawayItems = takeawayItems; globalThis.canhBaoCu = canhBaoCu; globalThis.NGAY_CU_SAU_GIO = NGAY_CU_SAU_GIO; globalThis.uocDong = uocDong; globalThis.khoLanhCua = khoLanhCua; globalThis.setKhoLanh = (x) => { KHO_LANH = x; };";
  vm.createContext(sandbox);
  vm.runInContext(ma, sandbox);
  return sandbox;
}

let sb;
test("sandbox chạy được và đủ hàm dựng khối", () => {
  sb = dungSandbox();
  ["renderDay", "renderSearch", "renderSide", "itemHtml", "dayHead", "sessions", "pdfCard",
   "pdfCho", "ganSuKienTai", "switchLang", "rankItem", "highlight", "fold", "parseQuery",
   "renderChips", "resetFilters", "openHistory", "closeHistory", "applyStatic", "route"]
    .forEach((ten) => assert.strictEqual(typeof sb[ten], "function", "thiếu hàm " + ten));
});

test("không còn mã màu viết cứng trong index.html (chỉ dùng token)", () => {
  const toanBo = html.replace(/design-tokens\.css/g, "");
  const mai = toanBo.match(/#[0-9A-Fa-f]{3,8}\b/g) || [];
  assert.deepStrictEqual(mai, [], "còn hex cứng trong trang: " + mai.join(", "));
  assert.ok(/\.act\[data-done\]\s*\{\s*color:\s*var\(--color-success\);/.test(css),
    "nút trạng thái phải dùng token --color-success (không kèm giá trị dự phòng)");
});

test("cảnh báo khi kho đã lâu chưa có bản mới", () => {
  const ban = { date: "2026-12-08", generated: "10:00 ngày 08/12/2026" };
  assert.strictEqual(sb.canhBaoCu({ "2026-12-08": ban }, new Date("2026-12-08T10:00:00")), "",
    "vừa cập nhật xong thì không được cảnh báo");

  sb.state.lang = "vi";           // mặc định giao diện là tiếng Anh; ca này kiểm tra bản tiếng Việt
  const cu = sb.canhBaoCu({ "2026-12-08": ban }, new Date("2026-12-09T16:00:00"));
  assert.ok(cu.includes("08/12/2026"), "cảnh báo phải nêu bản mới nhất đang có");
  assert.ok(cu.includes("10:00"), "cảnh báo phải nêu giờ của bản mới nhất");
  assert.ok(/chưa được cập nhật/.test(cu), "thiếu câu giải thích cho người đọc");
  assert.ok(sb.NGAY_CU_SAU_GIO >= 12, "ngưỡng cảnh báo quá thấp, bản tin 2 lần/ngày sẽ báo sai");

  const s = dungSandbox();
  s.state.lang = "en";
  const cuEn = s.canhBaoCu({ "2026-12-08": ban }, new Date("2026-12-09T16:00:00"));
  assert.ok(/not been updated/i.test(cuEn), "bản tiếng Anh phải có câu riêng");
});

test("dải cảnh báo có markup, ARIA và không in ra khi in giấy", () => {
  assert.ok(/<p class="stale" id="stale" hidden role="status">/.test(html), "thiếu dải cảnh báo (ẩn sẵn)");
  assert.ok(/id="staletext"/.test(html), "thiếu chỗ đặt nội dung cảnh báo");
  assert.ok(/@media print \{ \.stalewrap \{ display: none; \} \}/.test(css), "dải cảnh báo không được in ra");
  assert.ok(/\.stale \{[^}]*background:\s*var\(--color-stale-bg\)/.test(css), "dải cảnh báo phải dùng token màu");
  const fg = (new RegExp("--color-stale-ink:\\s*(#[0-9A-Fa-f]{6})").exec(tokens) || [])[1];
  const bg = (new RegExp("--color-stale-bg:\\s*(#[0-9A-Fa-f]{6})").exec(tokens) || [])[1];
  assert.ok(fg && bg, "thiếu token màu cho dải cảnh báo");
  assert.ok(contrast(fg, bg) >= 4.5, "chữ cảnh báo chỉ đạt " + contrast(fg, bg).toFixed(2) + ":1");
});

/* ================= 3. Chuỗi song ngữ ================= */
test("hai bảng i18n có cùng bộ khóa", () => {
  const vi = Object.keys(sb.I18N.vi).sort();
  const en = Object.keys(sb.I18N.en).sort();
  const thieuEn = vi.filter((k) => !en.includes(k));
  const thuaEn = en.filter((k) => !vi.includes(k));
  assert.deepStrictEqual(thieuEn, [], "khóa thiếu bản tiếng Anh: " + thieuEn.join(", "));
  assert.deepStrictEqual(thuaEn, [], "khóa lạ trong bản tiếng Anh: " + thuaEn.join(", "));
});

test("mọi khóa dùng trong t() đều tồn tại", () => {
  const dung = new Set();
  const re = /\bt\("([a-zA-Z0-9_-]+)"/g;
  let m;
  while ((m = re.exec(script))) dung.add(m[1]);
  const thieu = [...dung].filter((k) => sb.I18N.vi[k] === undefined && sb.I18N.en[k] === undefined);
  assert.deepStrictEqual(thieu, [], "khóa i18n không tồn tại: " + thieu.join(", "));
});

test("câu chữ tiếng Việt không lẫn chuỗi kỹ thuật", () => {
  const vi = sb.I18N.vi;
  const kho = JSON.stringify(vi);
  ["Tin cả ngày =", "bản sáng (0", "generated_at", "editions", "null", "undefined"].forEach((x) =>
    assert.ok(!kho.includes(x), "còn chuỗi kỹ thuật: " + x));
  assert.ok(/Tổng hợp|cả hai lần cập nhật/.test(vi.note_all), "thiếu câu giải thích phiên");
  assert.ok(/Cập nhật lần cuối/.test(vi.last_updated("08:00")), "thiếu nhãn 'Cập nhật lần cuối'");
});

test("đổi ngôn ngữ không làm mất bộ lọc trên URL", () => {
  const s = dungSandbox();
  s.state.days = ["2026-12-07"];
  s.state.info["2026-12-07"] = { count: 10 };
  s.state.lang = "vi";
  s.location.hash = "d=2026-12-07&s=cafef&e=sang";
  s.switchLang("en");
  assert.ok(/l=en/.test(s.location.hash), "thiếu tham số ngôn ngữ");
  assert.ok(/s=cafef/.test(s.location.hash) && /e=sang/.test(s.location.hash), "mất bộ lọc khi đổi ngôn ngữ");
  assert.ok(/d=2026-12-07/.test(s.location.hash), "mất ngày đang xem");
});

/* ================= 4. Chọn tệp PDF ================= */
test("pdfCho() chọn đúng tệp theo ngôn ngữ", () => {
  sb.state.info["2026-12-07"] = {
    editions: ["sang", "chieu"],
    reports: {
      sang: { vi: "pdf/a-sang.pdf", en: "pdf/a-sang-en.pdf", bilingual: "pdf/a-sang-bi.pdf" },
      chieu: { vi: "pdf/a-chieu.pdf" },
    },
  };
  sb.state.ed = "";
  const co = sb.pdfCho("2026-12-07");
  assert.strictEqual(co.vi.href, "pdf/a-sang.pdf");
  assert.strictEqual(co.en.href, "pdf/a-sang-en.pdf");
  assert.strictEqual(co.bilingual.href, "pdf/a-sang-bi.pdf");
});

test("pdfCho() tôn trọng bộ lọc phiên", () => {
  sb.state.ed = "chieu";
  const co = sb.pdfCho("2026-12-07");
  assert.strictEqual(co.vi.href, "pdf/a-chieu.pdf");
  assert.strictEqual(co.en, undefined, "bản chiều chưa có tiếng Anh");
  sb.state.ed = "";
});

test("pdfCho() lùi về cấu trúc cũ và bỏ qua đường dẫn lạ", () => {
  sb.state.info["2026-11-01"] = { editions: ["sang"], pdfs: { sang: "pdf/cu.pdf" } };
  assert.strictEqual(sb.pdfCho("2026-11-01").vi.href, "pdf/cu.pdf");
  sb.state.info["2026-11-02"] = { editions: ["sang"], reports: { sang: { en: "javascript:alert(1)" } } };
  assert.strictEqual(Object.keys(sb.pdfCho("2026-11-02")).length, 0);
});

test("pdfCard() nêu rõ ngày, 3 phiên bản và trạng thái chưa có", () => {
  sb.state.lang = "vi";
  const out = sb.pdfCard("2026-12-07");
  assert.ok(/Báo cáo PDF/.test(out), "thiếu tiêu đề khối PDF");
  assert.ok(/07\/12\/2026/.test(out), "thiếu ngày cụ thể");
  assert.ok(/data-pdf="pdf\/a-sang-en.pdf"/.test(out), "thiếu liên kết bản tiếng Anh");
  assert.ok(/rel="noopener"/.test(out) && !/href="javascript:/.test(out));
  const thieu = sb.pdfCard("2026-11-02");
  assert.ok(/Chưa có/.test(thieu), "thiếu trạng thái 'Chưa có'");
  assert.ok(!/data-pdf=/.test(thieu), "không được tạo liên kết khi thiếu tệp");
  sb.state.lang = "en";
  assert.ok(/PDF report/.test(sb.pdfCard("2026-12-07")));
  sb.state.lang = "vi";
});

/* ================= 5. Thẻ tin: thứ tự phân cấp ================= */
test("itemHtml() phân cấp: nhãn → tiêu đề → tóm tắt → footer", () => {
  sb.state.lang = "vi";
  const out = sb.itemHtml({
    time: "07/12/2026 08:15", source: "CafeF", category: "Chứng khoán",
    title: "VN-Index vượt 1.300 điểm", summary: "Thanh khoản tăng mạnh.",
    link: "https://example.com/a", ed: "sang",
  });
  const iHead = out.indexOf("story__headline"), iMeta = out.indexOf("story__meta"),
        iSum = out.indexOf("story__summary"), iFooter = out.indexOf("story__footer");
  const iActs = out.indexOf("story__acts");
  assert.ok(iMeta > -1 && iHead > iMeta && iSum > iHead && iFooter > iSum && iActs > iFooter,
    "thứ tự phải là nhãn → tiêu đề → tóm tắt → footer");
  assert.ok(/<h3 class="story__headline">/.test(out), "tiêu đề phải là h3");
  assert.ok(/story__footer[\s\S]*story__time num">08:15</.test(out), "giờ đăng phải nằm trong footer");
  assert.ok(/story__footer[\s\S]*story__ed story__ed--sang">Buổi sáng</.test(out), "nhãn phiên phải nằm trong footer");
  assert.ok(!/story__time/.test(out.split("story__headline")[0]), "không được lặp giờ trong nhãn trên");
  assert.ok(/target="_blank" rel="noopener noreferrer"/.test(out), "liên kết gốc thiếu rel an toàn");
  assert.ok(!/S<\/span>|>C<\/span>/.test(out), "không hiển thị mã phiên S/C");
});

test("panel thẻ tin dùng chung cho UAE và Việt Nam", () => {
  const s = dungSandbox();
  s.state.lang = "vi";
  const samples = [
    { market: "UAE", source: "WAM", category: "Economy", title: "Tin UAE", summary: "Tóm tắt UAE.", time: "22/12/2026 05:15", ed: "sang", link: "https://example.com/uae" },
    { market: "VN", source: "CafeF", category: "Kinh tế Vĩ mô", title: "Tin Việt Nam", summary: "Tóm tắt Việt Nam.", time: "22/12/2026 07:10", ed: "sang", link: "https://example.com/vn" },
  ];
  samples.forEach((item) => {
    const out = s.itemHtml(item);
    assert.ok(/class="story"/.test(out), "thiếu khung panel cho " + item.market);
    assert.ok(/story__meta[\s\S]*story__src/.test(out), "thiếu nguồn ở nhãn trên");
    assert.ok(/story__footer[\s\S]*story__details/.test(out), "thiếu footer metadata cho " + item.market);
    assert.ok(/story__footer[\s\S]*story__time/.test(out) && /story__footer[\s\S]*story__acts/.test(out),
      "footer phải có giờ và hành động cho " + item.market);
    assert.ok(out.indexOf("story__summary") < out.indexOf("story__footer"), "footer phải nằm sau tóm tắt");
  });
  assert.ok(/\.story__footer\s*\{[^}]*border-top:\s*1px solid var\(--color-border-subtle\)/.test(css),
    "footer cần đường kẻ mảnh kiểu panel");
  assert.ok(/@media \(hover: none\)[\s\S]*\.story__acts\s*\{\s*opacity:\s*1/.test(css),
    "thao tác phải nhìn thấy trên màn hình cảm ứng");
});

test("tóm tắt EN UAE chỉ hiển thị bản AI đã hoàn chỉnh", () => {
  const s = dungSandbox();
  const oil = {
    title: "2026 oil supply shock", title_en: "2026 oil supply shock",
    summary: "Tóm tắt tiếng Việt.", summary_en: "How the world averted a record oil price spike amid the war-driven 2026 supply crunch",
    market: "UAE", source: "Gulf News", link: "https://example.com/oil",
  };
  const wam = {
    title: "Canadian Finance Minister discusses cooperation", title_en: "Canadian Finance Minister discusses cooperation",
    summary: "Tóm tắt tiếng Việt.", summary_en: "A complete sentence. The…",
    market: "UAE", source: "WAM", link: "https://example.com/wam",
  };
  const oilHtml = s.itemHtml(oil, null, { lang: "en" });
  const wamHtml = s.itemHtml(wam, null, { lang: "en" });
  assert.ok(!oilHtml.includes("2026 supply crunch"), "mô tả nguồn UAE dù đủ dấu cũng không được in thay bản AI");
  assert.ok(/English summary for this story is not ready yet/.test(oilHtml), "bản nguồn phải chuyển sang trạng thái chưa sẵn sàng");
  assert.ok(!wamHtml.includes("The…") && !wamHtml.includes("The..."), "không được hiển thị đoạn cụt The…");
  const asciiWamHtml = s.itemHtml({ ...wam, summary_en: "A complete sentence. The..." }, null, { lang: "en" });
  assert.ok(!asciiWamHtml.includes("The..."), "dấu ba chấm ASCII cũng phải bị chặn");

  const fixed = {
    ...wam, summary_en_ai: true, summary_en_source: "gemini",
    summary_en: "François-Philippe Champagne discussed economic and educational cooperation with students at Canadian University Dubai.",
  };
  const fixedHtml = s.itemHtml(fixed, null, { lang: "en" });
  assert.ok(fixedHtml.includes(fixed.summary_en), "bản tóm tắt AI ngắn đã hoàn chỉnh phải hiển thị nguyên văn");
  assert.ok(fixed.summary_en.length <= 240 && fixed.summary_en.endsWith("."), "tóm tắt phải ngắn và đủ dấu");
  const aiThieuDau = { ...fixed, summary_en: fixed.summary_en.slice(0, -1) };
  assert.ok(s.itemHtml(aiThieuDau, null, { lang: "en" }).includes(fixed.summary_en),
    "bản AI thiếu dấu cuối có thể được hoàn thiện mà không dùng mô tả nguồn");
});

test("bốn tin UAE 2026-12-26 đều hiển thị tóm tắt EN đã dịch", () => {
  const day = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "2026-12-26.json"), "utf8"));
  const ids = new Set([
    "gn:d01efeaa-5074-42b4-84bd-b3a73c529686",
    "gn:cb41e102-5a75-4876-b2fe-5e5afa113ed6",
    "e247:9254",
    "e247:9257",
  ]);
  const stories = day.sections.flatMap((section) => section.items || [])
    .filter((item) => ids.has(item.story_id));
  assert.strictEqual(stories.length, 4, "phải có đủ bốn tin UAE được sửa");
  for (const story of stories) {
    assert.strictEqual(story.summary_en_ai, true, `${story.story_id} thiếu nhãn bản dịch AI`);
    assert.strictEqual(story.summary_en_source, "gemini", `${story.story_id} sai nguồn tóm tắt`);
    const out = sb.itemHtml(story, null, { lang: "en" });
    assert.ok(out.includes(story.summary_en), `${story.story_id} thiếu tóm tắt EN`);
    assert.ok(!out.includes("The English summary for this story is not ready yet"),
      `${story.story_id} vẫn hiện thông báo chưa sẵn sàng`);
  }
});

test("itemHtml() chống XSS và chặn link lạ", () => {
  const out = sb.itemHtml({ title: "<img src=x onerror=alert(1)>", summary: "<b>", link: "javascript:alert(1)" });
  assert.ok(!/<img/.test(out), "không escape tiêu đề");
  assert.ok(!/href=/.test(out), "phải bỏ liên kết javascript:");
});

test("bản tiếng Anh gắn nhãn Chưa dịch khi còn tiếng Việt", () => {
  sb.state.lang = "en";
  const out = sb.itemHtml({ title: "Lãi suất điều hành giữ nguyên", summary: "Ngân hàng Nhà nước", ed: "sang" });
  assert.ok(/Not translated/.test(out), "thiếu nhãn chưa dịch");
  sb.state.lang = "vi";
});

/* ================= 6. Dữ liệu thật: dựng cả trang ================= */
function fetchThat() {
  return (url) => {
    const p = path.join(DOCS, url.replace(/^\.\//, ""));
    if (!fs.existsSync(p)) return Promise.resolve({ ok: false, status: 404, json: () => Promise.reject(new Error("404")) });
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(JSON.parse(fs.readFileSync(p, "utf8"))) });
  };
}

testAsync("renderDay() dựng trang thật của ngày mới nhất", async () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const ngay = idx.days[0].date;
  const s = dungSandbox();
  s.fetch = fetchThat();
  s.state.lang = "vi";
  s.state.days = idx.days.map((d) => d.date);
  idx.days.forEach((d) => { s.state.info[d.date] = d; });
  s.state.sec = ""; s.state.ed = "";
  await s.renderDay(ngay);
  const out = s.$nodes.get("main").innerHTML;
  assert.ok(out.length > 2000, "trang quá ngắn, có thể dựng lỗi");
  assert.ok(/class="dayhead[^"]*"/.test(out), "thiếu khối đầu ngày");
  assert.ok(/class="sessions"/.test(out), "thiếu bộ chọn phiên");
  // PDF nay nằm ở cột phải (rail), không còn trong nội dung chính
  const rail = s.$nodes.get("rail").innerHTML;
  assert.ok(/class="pdfcard[^"]*"/.test(rail), "thiếu khối PDF trong cột phải");
  assert.ok(/takes/.test(rail), "thiếu khối tóm tắt nhanh");
  assert.ok(/class="daylead"/.test(out), "thiếu câu dẫn của ngày");
  const tick = s.$nodes.get("tickerinner").innerHTML;
  assert.ok(/class="tick/.test(tick), "thiếu dải chỉ báo thị trường");
  assert.ok(/class="quick/.test(s.$nodes.get("quicks").innerHTML), "thiếu lọc nhanh theo chuyên mục");
  assert.ok((out.match(/class="story/g) || []).length > 10, "quá ít tin được dựng");
  // Chỉ soi phần CHỮ hiển thị: link Google News thật có thể chứa chuỗi "NaN"/"undefined"
  // trong mã base64 (đã gặp với bản tin 08/12 chiều), không phải lỗi dựng trang.
  const chu = out.replace(/href="[^"]*"/g, "").replace(/src="[^"]*"/g, "").replace(/data-[a-z-]+="[^"]*"/g, "");
  assert.ok(!/undefined/.test(chu), "có chuỗi undefined trong nội dung hiển thị");
  assert.ok(!/NaN/.test(chu), "có NaN trong nội dung hiển thị");
  assert.ok(!/<script/i.test(out), "không được chèn script từ dữ liệu");
  const side = s.$nodes.get("sidelist").innerHTML;
  assert.ok(/class="month"/.test(side) && /class="dayrow/.test(side), "lịch sử chưa dựng đúng");
  assert.ok(/aria-current="page"/.test(side), "ngày đang xem chưa được đánh dấu");
});

testAsync("dữ liệu thật: mọi tin đều có nhãn phiên hợp lệ", async () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const s = dungSandbox();
  s.fetch = fetchThat();
  const ngay = idx.days[0].date;
  const d = await s.loadDay(ngay);
  let tong = 0;
  d.sections.forEach((sec) => sec.items.forEach((it) => {
    tong++;
    assert.ok(it.ed === "sang" || it.ed === "chieu", "tin thiếu phiên: " + it.title);
  }));
  assert.strictEqual(tong, d._n.sang + d._n.chieu, "đếm phiên không khớp tổng số tin");
  assert.ok(tong === idx.days[0].count, "số tin lệch index.json");
});

testAsync("renderSearch() chỉ trả về tin khớp từ khóa", async () => {
  const s = dungSandbox();
  s.fetch = fetchThat();
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  // Repo mới có thể mới chỉ có vài ngày dữ liệu, hoặc chưa ngày nào nhắc tới "lãi suất": khi đó bỏ qua
  // (bài kiểm tra này cần dữ liệu thật có từ khóa để kiểm chứng việc tô sáng).
  const tuNgay = idx.days[Math.min(3, idx.days.length - 1)];
  if (!tuNgay) return;
  const coTuKhoa = idx.days.slice(0, Math.min(4, idx.days.length)).some((d) => {
    const f = path.join(DOCS, "data", d.date + ".json");
    return fs.existsSync(f) && /lãi suất/i.test(fs.readFileSync(f, "utf8"));
  });
  if (!coTuKhoa) return;
  s.state.lang = "vi";
  s.state.days = idx.days.map((d) => d.date);
  idx.days.forEach((d) => { s.state.info[d.date] = d; });
  s.state.shown = 20;
  await s.renderSearch(new URLSearchParams("q=lãi suất&from=" + tuNgay.date + "&to=" + idx.days[0].date));
  const out = s.$nodes.get("main").innerHTML;
  assert.ok(/Kết quả tìm kiếm/.test(out), "thiếu tiêu đề kết quả");
  assert.ok(/<mark>/.test(out), "không tô sáng từ khóa");
  assert.ok(/class="result-day"/.test(out), "thiếu nhóm theo ngày");
  assert.ok(!/undefined/.test(out), "có undefined trong kết quả");
});

testAsync("tìm kiếm không phân biệt dấu hoạt động", async () => {
  const s = dungSandbox();
  s.state.lang = "vi";
  const d = { sections: [{ id: "cafef", group: "Trong nước", title: "CafeF", items: [
    { title: "Lãi suất liên ngân hàng giảm", summary: "", ed: "sang" },
  ] }] };
  s.state.cache["2026-12-01"] = d;
  s.state.days = ["2026-12-01"];
  s.state.info["2026-12-01"] = { count: 1 };
  s.state.shown = 50;
  await s.renderSearch(new URLSearchParams("q=lai suat"));
  const out = s.$nodes.get("main").innerHTML;
  assert.ok(/liên ngân hàng giảm/.test(out), "không khớp khi bỏ dấu");
  assert.ok(/<mark>/.test(out), "không tô sáng khi bỏ dấu");
});

/* ================= 6b. Ba yêu cầu sửa lỗi giao diện ================= */
test("không còn dòng 'Đọc bài gốc' nhưng tiêu đề vẫn dẫn tới bài gốc", () => {
  sb.state.lang = "vi";
  const out = sb.itemHtml({
    title: "Tiêu đề thử", summary: "Tóm tắt", source: "CafeF",
    time: "07/12/2026 07:31", link: "https://example.com/bai-viet", ed: "sang",
  });
  // Không còn dòng chữ "Đọc bài gốc" hiển thị; nay là nhãn trợ năng của nút biểu tượng
  const chuHienThi = out.replace(/\b(aria-label|title)="[^"]*"/g, " ").replace(/<[^>]+>/g, " ");
  assert.ok(!/Đọc bài gốc/.test(chuHienThi), "vẫn còn chữ 'Đọc bài gốc' hiển thị");
  assert.ok((out.match(/aria-label="Đọc bài gốc"/g) || []).length === 1, "thiếu nút mở bài gốc có nhãn trợ năng");
  assert.ok(!/↗/.test(out), "vẫn còn mũi tên ↗");
  assert.ok(!/story__read/.test(out), "vẫn còn khối .story__read");
  assert.ok(/<h3 class="story__headline"><a href="https:\/\/example\.com\/bai-viet"/.test(out),
    "tiêu đề phải là liên kết tới bài gốc");
  assert.ok(/rel="noopener noreferrer"/.test(out), "liên kết thiếu rel an toàn");

  const en = (sb.state.lang = "en", sb.itemHtml({ title: "T", summary: "S", link: "https://e.com/x" }));
  assert.ok(!/Read the original/.test(en), "bản tiếng Anh vẫn còn nhãn đọc bài gốc");
  sb.state.lang = "vi";
});

test("khối PDF tách bạch tiêu đề / mô tả / nút tải", () => {
  const html = sb.pdfCard("2026-12-07");
  assert.ok(/class="pdfcard__text"/.test(html), "thiếu lớp bọc chữ");
  assert.ok(/<span class="pdfcard__title">/.test(html) && /<span class="pdfcard__sub">/.test(html),
    "tiêu đề và mô tả phải là hai phần tử riêng");
  assert.ok(/class="pdfcard__actions"/.test(html), "thiếu nhóm nút tải");
  const iTitle = html.indexOf("pdfcard__title"), iSub = html.indexOf("pdfcard__sub"),
        iAct = html.indexOf("pdfcard__actions");
  assert.ok(iTitle < iSub && iSub < iAct, "thứ tự phải là tiêu đề → mô tả → nút");
  // Mô tả không dính vào từ "Báo cáo PDF"
  assert.ok(!/Báo cáo PDFBản tin/.test(html), "chữ bị dính: 'Báo cáo PDFBản tin'");
  assert.ok(/· 3 phiên bản/.test(html), "mô tả phải nêu rõ số phiên bản");
});

test("thành phần con của khối flex-column đều là block (chống dính chữ)", () => {
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  // .pdfcard__text và .brand__text là flex-column: các span con phải display:block
  [".pdfcard__title", ".pdfcard__sub", ".brand__name", ".brand__tagline"].forEach((sel) => {
    const re = new RegExp("\\" + sel + "\\s*\\{([^}]*)\\}");
    const m = re.exec(css);
    assert.ok(m, "thiếu rule " + sel);
    assert.ok(/display:\s*block/.test(m[1]), sel + " phải có display:block");
  });
});

test("có segmented control chọn phiên với 3 lựa chọn", () => {
  sb.state.lang = "vi";
  sb.state.ed = "";
  const out = sb.sessions("2026-12-07", { sang: { generated_at: "07:31 ngày 07/12/2026" },
                                          chieu: { generated_at: "16:31 ngày 07/12/2026" } },
                          { sang: 65, chieu: 62 }, undefined);
  const segs = out.match(/class="segment"/g) || [];
  assert.strictEqual(segs.length, 3, "phải có 3 nút phiên");
  ["Cả ngày", "Buổi sáng", "Buổi chiều"].forEach((n) =>
    assert.ok(out.includes(n), "thiếu nhãn " + n));
  assert.ok(/aria-current="page"/.test(out), "không đánh dấu phiên đang chọn");
  // Giờ cập nhật nay nằm NGAY TRONG nút phiên, cạnh số tin (một cụm liền, không rời rạc)
  assert.ok(/07:31/.test(out) && /16:31/.test(out), "thiếu giờ cập nhật lấy từ dữ liệu");
  assert.ok(/class="segment__t[^"]*">07:31/.test(out), "giờ sáng phải nằm trong nút Buổi sáng");
  assert.ok(!/aria-current="page"[^>]*>[^<]*Buổi sáng/.test(out), "mặc định phải là Cả ngày");

  sb.state.ed = "sang";
  const sang = sb.sessions("2026-12-07", { sang: {}, chieu: {} }, { sang: 65, chieu: 62 });
  assert.ok(/aria-current="page"[^>]*>.*?Buổi sáng/s.test(sang), "chọn sáng phải đánh dấu đúng nút");
  sb.state.ed = "";
});

/* ================= 6b. Chế độ song ngữ ================= */
test("chế độ song ngữ: có nút chuyển, hai cột VI/EN dùng chung dữ liệu", () => {
  const out = sb.biHtml({ title: "Tin tiếng Việt", title_en: "English headline",
                          summary: "Tóm tắt", summary_en: "Summary", link: "https://example.com/a",
                          source: "VnExpress", category: "trong-nuoc", ed: "sang" }, null, { lead: false });
  // một hàng, hai cột, mỗi cột khai báo ngôn ngữ
  assert.ok(/class="story story--bi"/.test(out), "thiếu khung hai cột");
  assert.ok(out.indexOf('lang="vi"') < out.indexOf('lang="en"'), "cột tiếng Việt phải đứng trước");
  assert.ok(/story__col--vi/.test(out) && /story__col--en/.test(out), "thiếu cột ngôn ngữ");
  // nội dung lấy từ đúng trường dữ liệu
  assert.ok(/Tin tiếng Việt/.test(out) && /Tóm tắt/.test(out), "cột VI sai nội dung");
  assert.ok(/English headline/.test(out) && /Summary/.test(out), "cột EN sai nội dung");
  // nhãn phiên đổi theo ngôn ngữ của từng cột
  assert.ok(/Buổi sáng/.test(out) && /Morning/.test(out), "nhãn phiên chưa dịch theo cột");
  // mỗi cột có tiêu đề + nút mở bài gốc; tất cả phải trỏ cùng một bài
  const links = out.match(/href="https:\/\/example\.com\/a"/g) || [];
  assert.strictEqual(links.length, 4, "mỗi cột phải có 2 liên kết tới bài gốc");
});

test("chế độ song ngữ: bật/tắt qua tham số v=bi và có CSS hai cột", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  assert.ok(/id="btnview"/.test(html), "thiếu nút chuyển chế độ");
  assert.ok(/aria-pressed="false"[^>]*data-i18n-title="view_toggle_title"/.test(html), "nút thiếu trạng thái/tooltip");
  assert.ok(/p\.get\("v"\) === "bi"/.test(html), "route chưa đọc tham số v");
  assert.ok(/state\.view === "bilingual" \? "&v=bi"/.test(html), "link chưa giữ chế độ xem");
  // CSS: lưới hai cột, có nhánh xếp chồng cho màn hẹp
  assert.ok(/\.story--bi\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\) minmax\(0, 1fr\);/.test(html), "thiếu lưới hai cột");
  // Mỗi cột là một thẻ riêng cùng chiều cao (không còn một khung chung với cột dài/cột ngắn)
  assert.ok(/\.story--bi > \.story__col > \.story \{[^}]*flex: 1 1 auto/.test(css),
    "mỗi cột phải là một thẻ co giãn hết chiều cao");
  assert.ok(/\.story--bi \{[^}]*align-items: stretch/.test(css), "hai cột phải cùng chiều cao");
  assert.ok(/@media \(max-width: 767px\)[\s\S]{0,6000}\.story--bi\s*\{\s*grid-template-columns:\s*minmax\(0, 1fr\);/.test(html),
    "thiếu nhánh xếp chồng trên mobile");
});

test("song ngữ: tiêu đề ngắn được kéo cao bằng tiêu đề dài (tóm tắt thẳng hàng)", () => {
  const ngan = { title: "Tin ngắn", title_en: "Short", summary: "A", summary_en: "B",
                 link: "https://example.com/a", source: "VnExpress", category: "trong-nuoc" };
  const dai = { title: "Mục lục Nghiên cứu Kinh tế - Tài chính Online số 1201, tháng 12/2026",
                title_en: "Table of Contents - Online Economic and Financial Research No. 1201, December 2026",
                summary: "A", summary_en: "B", link: "https://example.com/b",
                source: "VnExpress", category: "trong-nuoc" };

  const a = sb.biHtml(ngan, null, {}), b = sb.biHtml(dai, null, {});
  assert.ok(/--bi-head-lines: [1-4]/.test(a), "thiếu biến đếm số dòng tiêu đề");
  const dem = (h) => Number(/--bi-head-lines: (\d+)/.exec(h)[1]);
  assert.ok(dem(b) > dem(a), "tiêu đề dài phải cho số dòng lớn hơn tiêu đề ngắn");
  // số dòng luôn là số nguyên 1..4 để CSS tính chiều cao tối thiểu
  [dem(a), dem(b)].forEach((n) => assert.ok(Number.isInteger(n) && n >= 1 && n <= 4, "số dòng ngoài khoảng 1..4"));
  assert.strictEqual(sb.uocDong(""), 1, "tiêu đề rỗng phải là 1 dòng");
  assert.strictEqual(sb.uocDong("Một tiêu đề rất rất dài ".repeat(6)), 4, "phải chặn trên 4 dòng");
});

test("PDF của ngày cũ: hiện nút 'Lưu trữ' thay vì 'Chưa có bản PDF'", () => {
  const s = dungSandbox();
  const soLanh = { "2026-10": {
    ngay: ["2026-10-04"], release: "pdf-2026-10",
    file: ["2026-10-04-chieu.pdf", "2026-10-04-chieu-en.pdf", "2026-10-04-chieu-bi.pdf"],
    url: "https://github.com/x/y/releases/download/pdf-2026-10/{file}",
  } };
  s.setKhoLanh(soLanh);
  s.state.info["2026-10-04"] = { date: "2026-10-04", editions: ["chieu"], reports: {}, pdfs: {} };

  const cho = s.pdfCho("2026-10-04");
  assert.deepStrictEqual(Object.keys(cho).sort(), ["bilingual", "en", "vi"], "phải có đủ 3 bản từ kho lạnh");
  assert.ok(cho.vi.khoLanh === true, "phải đánh dấu là tải từ kho lạnh");
  assert.strictEqual(cho.vi.href,
    "https://github.com/x/y/releases/download/pdf-2026-10/2026-10-04-chieu.pdf", "sai URL tải");
  assert.strictEqual(cho.bilingual.href,
    "https://github.com/x/y/releases/download/pdf-2026-10/2026-10-04-chieu-bi.pdf", "sai URL bản song ngữ");

  const card = s.pdfCard("2026-10-04");
  assert.ok(!/is-na/.test(card), "không được còn ô 'Chưa có bản PDF'");
  assert.strictEqual((card.match(/is-archive/g) || []).length, 3, "phải có 3 nút Lưu trữ");
  assert.ok(s.I18N.vi.dl_archive && s.I18N.en.dl_archive, "thiếu nhãn Lưu trữ ở một ngôn ngữ");
  assert.ok(/kho lưu trữ/.test(s.I18N.vi.dl_archive_hint("04/10/2026")), "chú thích VI chưa rõ nghĩa");
});

test("ngày không có PDF và không có trong kho lạnh vẫn báo đúng", () => {
  const s = dungSandbox();
  s.setKhoLanh({ "2026-10": { ngay: ["2026-10-04"], file: [], url: "https://x/{file}" } });
  s.state.info["2026-10-11"] = { date: "2026-10-11", editions: ["sang"], reports: {}, pdfs: {} };
  // (dùng JSON vì object tạo trong sandbox vm có Object.prototype khác realm)
  assert.strictEqual(JSON.stringify(s.pdfCho("2026-10-11")), "{}", "ngày khác không được lấy nhầm link của tháng");
  assert.ok(/is-na/.test(s.pdfCard("2026-10-11")), "phải báo chưa có bản PDF");
  // ngày nằm trong tháng đã lưu trữ nhưng không có tên file -> không bịa link
  s.state.info["2026-10-04"] = { date: "2026-10-04", editions: ["sang"], reports: {}, pdfs: {} };
  assert.strictEqual(JSON.stringify(s.pdfCho("2026-10-04")), "{}", "không có tên file thì không được tạo link");
});

test("trang nạp sổ kho lạnh và hỏng file sổ không làm sập trang", () => {
  assert.ok(/fetchJson\("data\/_pdf_luu_tru\.json"/.test(html), "init chưa nạp sổ kho lạnh");
  const khoi = html.slice(html.indexOf('fetchJson("data/_pdf_luu_tru.json"'));
  assert.ok(/catch \(e\) \{ KHO_LANH = \{\}; \}/.test(khoi.slice(0, 400)), "thiếu xử lý khi không có sổ");
  assert.ok(/\.pdflink\.is-archive\s*\{/.test(css), "thiếu CSS cho nút Lưu trữ");
  assert.ok(/data\/index\.json/.test(html), "vẫn phải nạp index.json");
});

/* ================= 6d. Kiến trúc 3 cột & dải chỉ báo ================= */
test("card dùng chung token; rail + sidebar là card, đầu ngày/section thì không", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  // 1 class card dùng chung, mọi giá trị lấy từ token
  ["background", "border", "border-radius", "box-shadow"].forEach((prop) => {
    const block = (html.match(/\.card\s*\{[^}]*\}/) || [""])[0];
    assert.ok(new RegExp(prop + ":\\s*[^;]*var\\(--[\\w-]+\\)").test(block), "card thiếu " + prop + " từ token");
  });
  assert.ok(/\.card--lift:hover\s*\{[^}]*translateY\(-2px\)/.test(html), "hover không nổi lên");
  // sidebar vẫn là card có hover
  assert.ok(/<aside class="history card card--lift"/.test(html), "sidebar chưa là card có hover");
  // theo brief mới: đầu ngày và tiêu đề chuyên mục KHÔNG còn là card nặng nề
  assert.ok(!/class="dayhead card/.test(html), "đầu ngày vẫn còn là card hero");
  assert.ok(!/class="sec__head card"/.test(html), "tiêu đề chuyên mục vẫn còn là card");
  assert.ok(/\.sec__head\s*\{[^}]*border-bottom:\s*1px solid var\(--color-text-primary\)/.test(html),
    "tiêu đề chuyên mục phải có đường kẻ dưới mảnh");
  // nhấn mạnh tên báo
  assert.ok(/\.brand\s*\{[^}]*border-left:\s*3px solid var\(--color-brand\)/.test(html), "tên báo thiếu vạch nhấn");
  assert.ok(/\.brand__name\s*\{[^}]*font-weight:\s*var\(--weight-bold\)/.test(html), "tên báo chưa in đậm 700");
});

test("bố cục 3 cột: sidebar · nội dung · rail, có nhánh thu gọn", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  assert.ok(/grid-template-columns:\s*var\(--sidebar-w\) minmax\(0, 1fr\) var\(--rail-w\)/.test(css),
    "shell chưa chia 3 cột");
  assert.ok(/<aside class="rail"/.test(html), "thiếu cột phải trong markup");
  assert.ok(/@media \(max-width: 1279px\)[\s\S]{0,900}\.rail\s*\{[^}]*flex-direction:\s*row/.test(css),
    "<1280px phải gom rail thành hàng ngang");
  assert.ok(/@media \(max-width: 1023px\)[\s\S]{0,400}\.shell\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\);/.test(css),
    "tablet/mobile chưa về một cột");
  assert.ok(/\.history\s*\{[^}]*position:\s*sticky/.test(css), "sidebar phải dính khi cuộn");
  // Cột phải KHÔNG ghim và KHÔNG cuộn riêng: chỉ một thanh trượt của trang, và mọi nút
  // tải (kể cả Song ngữ) đều cuộn tới được. Xem test "một thanh trượt" bên dưới.
  const railCss = (css.match(/\.rail\s*\{[^}]*\}/) || [""])[0];
  assert.ok(!/position:\s*sticky/.test(railCss), "cột phải không được ghim khi cuộn nữa");
  assert.ok(!/overflow-y:\s*(auto|scroll)/.test(railCss), "cột phải không được có thanh trượt riêng");
});

test("script trong index.html phải parse được (chặn lỗi cú pháp làm trang trắng)", () => {
  // Đã từng xảy ra: một dấu nháy bị đổi thành nháy kép làm hỏng cả khối <script>,
  // trang mất toàn bộ nội dung mà chỉ hiện "Invalid or unexpected token".
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const ma = html.slice(html.lastIndexOf("<script>") + 8, html.lastIndexOf("</script>"));
  assert.doesNotThrow(() => new vm.Script(ma), "cú pháp JS trong trang hỏng");
});

test("cột phải: 3 hàng PDF dùng chung một lưới nên thẳng cột", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  const hang = (css.match(/\.rail \.pdflink\s*\{[^}]*\}/) || [""])[0];
  assert.ok(/display:\s*grid/.test(hang), "hàng tải phải là lưới để các cột thẳng nhau");
  const cot = (hang.match(/grid-template-columns:\s*([^;]+)/) || [])[1] || "";
  assert.strictEqual(cot.trim(), "minmax(0, 1fr) auto auto",
    "lưới phải có 3 cột: nhãn | mã + dung lượng | nút tải");
  // Mỗi hàng phải có đúng 3 ô con: nhãn · (mã + khung dung lượng) · mũi tên tải.
  // Thiếu một ô là hàng đó lệch cột so với hai hàng còn lại.
  const s = dungSandbox();
  const soLanh = {
    "2026-10": { ngay: ["2026-10-04"], release: "pdf-2026-10",
      file: ["2026-10-04-chieu.pdf", "2026-10-04-chieu-en.pdf", "2026-10-04-chieu-bi.pdf"],
      url: "https://github.com/x/y/releases/download/pdf-2026-10/{file}" },
  };
  [{ ngay: "2026-12-08", lanh: {}, edn: ["sang"] }, { ngay: "2026-10-04", lanh: soLanh, edn: ["chieu"] }]
  .forEach((ca) => {
    s.setKhoLanh(ca.lanh || {});
    s.state.info[ca.ngay] = { date: ca.ngay, editions: ca.edn, reports: {}, pdfs: {} };
    const card = s.pdfCard(ca.ngay);
    // mỗi hàng: từ 'class="pdflink' tới thẻ đóng đầu tiên (</a> hoặc </span>)
    const hang = card.split('class="pdflink').slice(1).map((x) => {
      const cat = [x.indexOf("</a>"), x.indexOf("</span></span>")].filter((i) => i > 0);
      return cat.length ? x.slice(0, Math.min.apply(null, cat)) : x;
    });
    assert.ok(hang.length >= 3, "phải có đủ 3 hàng tải: " + ca.ngay);
    hang.forEach((h) => {
      assert.strictEqual((h.match(/pdfcard__label/g) || []).length, 1, "thiếu ô nhãn: " + ca.ngay);
      assert.strictEqual((h.match(/pdfcard__meta/g) || []).length, 1, "thiếu ô mã + dung lượng: " + ca.ngay);
      assert.strictEqual((h.match(/pdfcard__size/g) || []).length, 1,
        "thiếu ô dung lượng giữ chỗ (cột sẽ lệch): " + ca.ngay);
    });
  });
});

test("vòng 23: bỏ dải 'Bắt đầu từ đâu', tin đầu tiên lên ngay dưới đầu ngày", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  // Dải "Where to start" trùng ý với khối Key takeaways ở cột phải -> xoá hẳn
  ["startpath", "startPath", "start_title", "start_meta"].forEach((x) =>
    assert.ok(!html.includes(x), "còn sót dải 'Bắt đầu từ đâu': " + x));
  // Đầu ngày không thêm tầng chữ nào khác trước tin đầu tiên
  assert.ok(/<div class="dayhead">' \+ dayHead\(date, lead\) \+/.test(html) ||
            /dayHead\(date, lead\)/.test(html), "đầu ngày chưa nhận câu dẫn");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  // câu dẫn nằm cùng hàng với ngày, không chiếm một tầng riêng
  assert.ok(/\.daylead\s*\{[^}]*margin:\s*0;/.test(css), "câu dẫn còn chiếm lề riêng");
  assert.ok(/\.daylead\s*\{[^}]*border-left:\s*1px solid/.test(css), "câu dẫn thiếu vạch ngăn với ngày");
  // vẫn giữ thanh tiến độ đọc (hữu ích, không trùng gì)
  assert.ok(/function capNhatTienDo/.test(html) && /id="readbar"/.test(html), "mất thanh tiến độ đọc");
});

test("vòng 24: thanh phiên + khu vực là MỘT khung; thị trường vẫn tách ở header", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  assert.ok(/function dayBar/.test(html), "thiếu hàm dựng thanh chọn phiên");
  const bar = (css.match(/\.daybar\s*\{[^}]*\}/) || [""])[0];
  assert.ok(/display:\s*inline-flex/.test(bar), "thanh chọn phải là một khung inline-flex");
  assert.ok(/border:\s*1px solid var\(--color-border\)/.test(bar), "thanh chọn thiếu viền chung");
  assert.ok(/\.daybar \.segmented\s*\{[^}]*border:\s*0/.test(css), "nhóm con vẫn còn viền riêng");

  const s2 = dungSandbox();
  s2.state.lang = "vi"; s2.state.ed = ""; s2.state.market = "uae"; s2.state.region = "intl";
  const out = s2.dayBar("2026-12-07",
    { sang: { generated_at: "07:31 ngày 07/12/2026" }, chieu: { generated_at: "16:31 ngày 07/12/2026" } },
    { sang: 65, chieu: 62 }, undefined, { dom: 20, intl: 45 });
  assert.strictEqual((out.match(/class="daybar"/g) || []).length, 1, "phải chỉ có MỘT thanh");
  assert.ok(/class="sessions"/.test(out), "thiếu bộ chọn phiên");
  assert.ok(/class="regions"/.test(out) && /daybar__split/.test(out), "thiếu nhóm khu vực hoặc vạch ngăn");
  assert.strictEqual((out.match(/class="segment"/g) || []).length, 3, "mất nút phiên");
  assert.strictEqual((out.match(/class="rseg"/g) || []).length, 3, "phải có Tất cả/Trong nước/Quốc tế");
  assert.ok(/aria-current="page"[^>]*>Quốc tế<span class="rseg__n num">45</.test(out), "khu vực đang chọn hoặc số tin sai");
  assert.ok(/Tất cả<span class="rseg__n num">65</.test(out), "Tất cả phải bằng tổng hai khu vực");
});

test("vòng 25: các nút chọn phiên cao bằng nhau, không lệch dòng", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  // lỗi cũ: .sessions còn margin-top từ thời là hàng riêng
  const ses = (css.match(/\n  \.sessions\s*\{[^}]*\}/) || [""])[0];
  assert.ok(ses && /margin:\s*0/.test(ses), "bộ chọn phiên còn lề riêng");
  assert.ok(!/margin-top/.test(ses), "bộ chọn phiên vẫn bị đẩy xuống");
  assert.ok(/\.daybar \.sessions[^{]*\{[^}]*display:\s*flex/.test(css), "thiếu luật căn hàng bộ chọn phiên/khu vực");
  assert.ok(/\.daybar \.segment[^{]*\{[^}]*height:\s*34px/.test(css), "nút phiên/khu vực chưa có chiều cao tuyệt đối");
});

test("dải chỉ báo: có thời lượng đọc thật, không lặp ô sáng/chiều", () => {
  const tick = sb.tickerMetrics({ _n: { sang: 70, chieu: 51 }, editions: {}, sections: [
    { id: "trong-nuoc", items: [{ source: "A", title: "a b c", summary: "d e f" }] }] });
  assert.ok(tick.some((m) => m.k === sb.t("ticker_read")), "thiếu ô thời lượng đọc");
  assert.ok(!tick.some((m) => m.k === sb.t("seg_sang")), "dải chỉ báo vẫn lặp lại ô Buổi sáng");
  assert.strictEqual(tick.filter((m) => m.k === sb.t("ticker_src_key")).length, 1, "ô nguồn tin bị lặp");
});

test("chỉ MỘT thanh trượt: cột phải không được cuộn riêng", () => {
  // Lỗi người dùng báo: sau khi sửa "cột phải bị cắt", trang hiện 2 thanh trượt
  // (một của trang, một của cột phải) — rối mắt. Cột phải phải trôi theo trang.
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  const rail = (css.match(/\.rail\s*\{[^}]*\}/) || [""])[0];
  assert.ok(/position:\s*static/.test(rail), "cột phải phải trôi theo trang (position: static)");
  assert.ok(!/overflow/.test(rail), "cột phải không được tự cuộn (sinh thanh trượt thứ hai)");
  assert.ok(!/max-height/.test(rail), "cột phải không được chặn chiều cao");
  // không còn phần JS đo chiều cao / gắn tabindex cho cột phải
  assert.ok(!/danhDauRailCuon/.test(html), "còn sót phần đo chiều cao cột phải");
  assert.ok(!/data-scroll/.test(html), "còn sót trạng thái cuộn riêng của cột phải");
  // vẫn phải cuộn tới được cả 3 nút tải (gồm Song ngữ) vì trang cuộn bình thường
  assert.ok(/\[\["vi", "dl_vi"\], \["en", "dl_en"\], \["bilingual", "dl_bi"\]\]/.test(html),
    "danh sách tải phải còn đủ 3 bản, gồm song ngữ");
});

test("không phần tử nào khác tự cuộn dọc trên desktop", () => {
  // Chỉ sidebar (danh sách ngày) và vùng kết quả tìm kiếm được cuộn riêng — có chủ đích,
  // vì chúng là danh sách dài trong khung cố định. Ngoài ra không được có thanh trượt nào.
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  const desktop = css.slice(0, css.indexOf("@media"));
  const tuCuon = [];
  const re = /([^{}]+)\{([^}]*)\}/g;
  let m;
  while ((m = re.exec(desktop))) {
    const chon = m[1].trim().split("\n").pop().trim();
    if (/overflow-y:\s*(auto|scroll)/.test(m[2])) tuCuon.push(chon);
  }
  tuCuon.forEach((chon) =>
    assert.ok(/history__list|search|results|prog|\.chipsbar/.test(chon), "phần tử tự cuộn ngoài ý muốn: " + chon));
});

test("header gọn: một tầng, search trong header, gom VI/EN/Song ngữ", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  assert.ok(/\.masthead__inner\s*\{[^}]*height:\s*64px/.test(css), "header không cao 64px");
  assert.ok(/class="masthead__search"[\s\S]{0,400}id="q"/.test(html), "ô tìm kiếm chưa nằm trong header");
  assert.ok(!/class="searchbar"/.test(html), "vẫn còn thanh tìm kiếm chiếm một tầng riêng");
  assert.ok(/id="langbar"[\s\S]{0,400}id="btnview"/.test(html), "VI/EN/Song ngữ chưa gom một nhóm");
  assert.ok(/⌘K/.test(html), "thiếu gợi ý phím tắt ⌘K");
  assert.ok(/e\.metaKey \|\| e\.ctrlKey/.test(html), "chưa xử lý phím tắt ⌘K/Ctrl+K");
});

test("dải chỉ báo thị trường lấy số liệu thật từ dữ liệu bản tin", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  assert.ok(/function tickerMetrics/.test(html), "thiếu hàm dựng dải chỉ báo");
  assert.ok(/function demNguon/.test(html), "thiếu phép đếm nguồn tin");
  // không được bịa chỉ số thị trường khi dữ liệu không có
  assert.ok(!/VN-Index[^"]*\b1[.,]\d{3}/.test(html), "có số liệu chỉ số bịa trong mã");
  const html_ = sb.tickerMetrics({
    _n: { sang: 70, chieu: 0 }, editions: {},
    sections: [{ id: "trong-nuoc", items: [{ source: "A" }, { source: "B" }] },
                { id: "quoc-te", items: [{ source: "C" }] }],
  });
  assert.ok(html_.length >= 5, "dải chỉ báo phải có ít nhất 5 ô");
  const tong = html_.filter((m) => m.k === sb.t("seg_day"))[0];
  assert.strictEqual(tong.v, 70, "ô tổng phải bằng số tin thật");
});

test("cột phải: tóm tắt nhanh 4 mục + 3 nút PDF có dung lượng thật", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  assert.ok(/function railTakeaways/.test(html), "thiếu khối tóm tắt nhanh");
  assert.ok(/function ganKichThuocPdf/.test(html), "thiếu bước lấy dung lượng PDF");
  assert.ok(/<aside class="rail"/.test(html), "thiếu cột phải");
  assert.ok(/takes/.test(html), "thiếu danh sách tóm tắt");
  // dung lượng chỉ hiện sau khi HEAD thành công, không bịa số
  assert.ok(/content-length/.test(html), "chưa đọc content-length của tệp PDF");
});

test("mỗi tin có hành động phụ chỉ hiện khi hover/focus", () => {
  const html = fs.readFileSync(path.join(DOCS, "index.html"), "utf8");
  const css = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  assert.ok(/function ganBieuTuongTin/.test(html), "thiếu phần gắn sự kiện hành động");
  assert.ok(/data-copy=/.test(html) && /data-save=/.test(html), "thiếu nút sao chép / lưu bài");
  assert.ok(/\.story__acts\s*\{[^}]*opacity:\s*0/.test(css), "hành động phải ẩn mặc định");
  assert.ok(/\.story:hover \.story__acts/.test(css) && /\.story:focus-within \.story__acts/.test(css),
    "hành động phải hiện khi hover và khi focus bàn phím");
});

/* ================= 6c. Dòng phụ của đầu ngày ================= */
test("đầu ngày: MỘT câu dẫn liền mạch, không còn các nhãn rời rạc", () => {
  // Trước đây là "Bản sáng cập nhật 10:06 · Bản chiều cập nhật 16:32" — hai mẩu máy móc,
  // không nói được gì với người đọc. Nay là một câu, và giờ đã nằm trong nút phiên.
  sb.state.ed = "";
  const has = { sang: { generated_at: "10:06 ngày 08/12/2026" },
                chieu: { generated_at: "16:32 ngày 08/12/2026" } };
  const cau = sb.dayLead(has, { sang: 70, chieu: 51 }, "2026-12-08", false, 0, 0, []);
  assert.ok(/121/.test(cau), "câu dẫn phải nêu tổng số tin thật");
  assert.ok(/16:32/.test(cau), "câu dẫn phải nêu giờ bản mới nhất");
  assert.ok(!/Bản sáng cập nhật|Bản chiều cập nhật/.test(cau), "vẫn còn nhãn rời rạc kiểu cũ");
  assert.ok(!/undefined|NaN/.test(cau), "câu dẫn bị lọt undefined/NaN");
  assert.ok(sb.dayLead(has, null, null, false, 0, 0, []) === "", "thiếu số liệu thì không bịa câu");

  sb.state.ed = "sang";
  const sang = sb.dayLead(has, { sang: 70, chieu: 51 }, "2026-12-08", false, 0, 0, []);
  assert.ok(/70/.test(sang) && /10:06/.test(sang), "câu dẫn của phiên sáng phải nêu số tin và giờ");
  sb.state.ed = "";
});

/* ================= 6d. Vòng 13: thẻ tin, tiêu đề đồng nhất, khu vực, nhãn S/C ================= */
/* --- 1. Đầu trang: logo 46px, tên 25px đậm, phụ đề 13.5px --- */
test("đầu trang: logo 44–48px, tên lớn đậm, phụ đề 13–14px màu dịu", () => {
  const mark = /\.brand__mark\s*\{([^}]*)\}/.exec(css);
  assert.ok(mark, "thiếu .brand__mark");
  const w = /width:\s*(\d+)px/.exec(mark[1]);
  assert.ok(w && +w[1] >= 44 && +w[1] <= 48, "logo phải 44–48px, đang là " + (w && w[1]));
  const name = /\.brand__name\s*\{([^}]*)\}/.exec(css);
  assert.ok(name, "thiếu .brand__name");
  const fs1 = /font-size:\s*(\d+(?:\.\d+)?)px/.exec(name[1]);
  assert.ok(fs1 && +fs1[1] >= 24 && +fs1[1] <= 26, "tên phải 24–26px, đang là " + (fs1 && fs1[1]));
  assert.ok(/font-weight:\s*var\(--weight-(bold|heavy|black|semi)\)/.test(name[1]), "tên phải đậm");
  const tag = /\.brand__tagline\s*\{([^}]*)\}/.exec(css);
  const fs2 = /font-size:\s*(\d+(?:\.\d+)?)px/.exec(tag[1]);
  assert.ok(fs2 && +fs2[1] >= 13 && +fs2[1] <= 14, "phụ đề phải 13–14px, đang là " + (fs2 && fs2[1]));
  assert.ok(/font-weight:\s*var\(--weight-medium\)/.test(tag[1]), "phụ đề phải weight medium");
  assert.ok(/color:\s*var\(--color-text-secondary\)/.test(tag[1]), "phụ đề phải dùng màu chữ dịu");
});

/* --- 2. Thẻ tin có khung + mọi tiêu đề cùng cỡ --- */
test("mỗi tin là thẻ trắng có khung, bo góc, đệm và nhịp dọc đều", () => {
  const m = /\.story\s*\{([^}]*)\}/.exec(css);
  assert.ok(m, "thiếu .story");
  const b = m[1];
  assert.ok(/background:\s*var\(--color-surface\)/.test(b), "thẻ phải nền trắng (token --color-surface)");
  assert.ok(/border:\s*1px solid var\(--color-border-card\)/.test(b), "thẻ phải có khung 1px màu #E2E8F0 (token)");
  assert.ok(/--color-border-card:\s*#E2E8F0/i.test(tokens), "thiếu token --color-border-card: #E2E8F0");
  assert.ok(/border-radius:\s*var\(--radius-lg\)/.test(b), "thẻ phải bo góc theo token");
  assert.ok(/padding:\s*var\(--space-5\)/.test(b), "thẻ phải đệm 20px (--space-5)");
  assert.ok(/margin-bottom:\s*var\(--space-4\)/.test(b), "phải có nhịp 16px giữa các thẻ");
});

test("hover thẻ tin: viền đậm hơn, đổ bóng nhẹ, nổi 1px, 200ms", () => {
  const m = /\.story:hover[^{]*\{([^}]*)\}/.exec(css);
  assert.ok(m, "thiếu trạng thái hover của thẻ tin");
  assert.ok(/border-color:\s*var\(--border-hover\)/.test(m[1]), "viền phải đổi sang token --border-hover");
  assert.ok(/box-shadow:\s*var\(--shadow-card-hover\)/.test(m[1]), "phải có đổ bóng nhẹ");
  assert.ok(/translateY\(-1px\)/.test(m[1]), "thẻ phải nổi lên 1px");
  const goc = /\.story\s*\{([^}]*)\}/.exec(css)[1];
  assert.ok(/transition:\s*[^;]*200ms/.test(goc), "chuyển động của thẻ phải 200ms");
});

test("mọi tiêu đề đúng 19px / 700 / 1.4 — không còn tin đầu to hơn", () => {
  const khai = [...css.matchAll(/\.story__headline\s*\{([^}]*)\}/g)];
  const coChu = khai.map((m) => (/font-size:\s*([^;]+);/.exec(m[1]) || [])[1]).filter(Boolean);
  assert.ok(coChu.length > 0, "không tìm thấy khai báo cỡ tiêu đề");
  coChu.forEach((v) => assert.strictEqual(v.trim(), "19px", "cỡ tiêu đề lệch chuẩn: " + v));
  const goc = khai.map((m) => m[1]).filter((b) => /font-size:\s*19px/.test(b))[0];
  assert.ok(/font-weight:\s*var\(--weight-bold\)/.test(goc), "tiêu đề phải weight bold");
  assert.ok(/line-height:\s*1\.4/.test(goc), "giãn dòng tiêu đề phải 1.4");
  // Không còn quy tắc nào đổi cỡ riêng cho tin đầu hoặc theo bề rộng màn hình
  assert.ok(!/\.story--lead\s+\.story__headline\s*\{[^}]*font-size/.test(css), "tin đầu không được to hơn");
  const trongMedia = [...css.matchAll(/@media[^{]*\{([\s\S]*?)\n  \}/g)].map((m) => m[1]).join("\n");
  assert.ok(!/\.story__headline[^{]*\{[^}]*font-size/.test(trongMedia),
    "không được đổi cỡ tiêu đề theo màn hình");
});

test("tiêu đề hover: đổi màu nhấn và gạch chân", () => {
  assert.ok(/\.story__headline a:hover\s*\{[^}]*color:\s*var\(--color-link\)/.test(css), "thiếu đổi màu khi hover");
  assert.ok(/\.story__headline a:hover\s*\{[^}]*background-size:\s*100%/.test(css), "thiếu gạch chân khi hover");
  assert.ok(/\.story__headline a\s*\{[^}]*cursor:\s*pointer/.test(css), "con trỏ phải là pointer");
});

/* --- 3. Tiêu đề chuyên mục --- */
test("tiêu đề chuyên mục 24–26px, có đường kẻ 2px và nhãn đếm bên phải", () => {
  const t = /\.sec__title\s*\{([^}]*)\}/.exec(css);
  const fs = /font-size:\s*(\d+(?:\.\d+)?)px/.exec(t[1]);
  assert.ok(fs && +fs[1] >= 24 && +fs[1] <= 26, "tiêu đề chuyên mục phải 24–26px, đang là " + (fs && fs[1]));
  assert.ok(/font-weight:\s*var\(--weight-bold\)/.test(t[1]), "tiêu đề chuyên mục phải bold");
  const head = /\.sec__head[^{]*\{([^}]*)\}/.exec(css);
  assert.ok(/border-bottom:\s*2px solid/.test(css), "thiếu đường kẻ 2px dưới tiêu đề chuyên mục");
  assert.ok(/\.sec__count\s*\{[^}]*margin-left:\s*auto/.test(css), "nhãn đếm phải nằm bên phải");
  assert.ok(/\.sec__eyebrow\s*\{[^}]*text-transform:\s*uppercase/.test(css), "nhãn nhỏ phải in hoa");
  assert.ok(head, "thiếu .sec__head");
});

test("không hover vào tiêu đề chuyên mục", () => {
  assert.ok(!/\.sec__title:hover|\.sec__head:hover/.test(css), "không được tạo hover cho tiêu đề chuyên mục");
});

/* --- 4. Thị trường (UAE / Việt Nam / …) --- */
const MARKETS = JSON.parse(fs.readFileSync(path.join(DOCS, "config", "markets.json"), "utf8"));
function sbThiTruong(id, lang) {
  const s2 = dungSandbox();
  s2.state.markets = JSON.parse(JSON.stringify(MARKETS.markets));
  s2.state.defaultMarket = MARKETS.default;
  s2.state.market = id === undefined ? "uae" : id;
  s2.state.lang = lang || "en";
  return s2;
}
const NGAY_MAU = {
  editions: { sang: { generated_at: "07:30" }, chieu: { generated_at: "16:30" } },
  generated_at: "16:30",
  sections: [
    { id: "trong-nuoc", group: "Trong nước", title: "VN macro", items: [
      { title: "VN 1", title_en: "VN 1", ed: "sang", source: "A", summary: "x", summary_en: "x", link: "https://a.example/1" },
      { title: "VN 2", title_en: "VN 2", ed: "chieu", source: "A", summary: "x", summary_en: "x", link: "https://a.example/2" }] },
    { id: "cafef", group: "Trong nước", title: "CafeF", items: [
      { title: "VN 3", title_en: "VN 3", ed: "sang", source: "B", summary: "x", summary_en: "x", link: "https://b.example/3" }] },
    { id: "uae-news", group: "Quốc tế", title: "UAE top", items: [
      { title: "UAE 1", title_en: "UAE 1", ed: "sang", source: "Gulf News", summary: "x", summary_en: "x", link: "https://g.example/1" }] },
    { id: "quoc-te", group: "Quốc tế", title: "Global", items: [
      { title: "G 1", title_en: "G 1", ed: "chieu", source: "C", summary: "x", summary_en: "x", link: "https://c.example/1" }] },
  ],
  _n: { sang: 3, chieu: 2 },
};

test("thị trường: cấu hình hợp lệ, mỗi chuyên mục thuộc đúng một thị trường hoặc là tin chung", () => {
  const ids = MARKETS.markets.map((m) => m.id);
  assert.strictEqual(new Set(ids).size, ids.length, "id thị trường bị trùng");
  assert.ok(ids.includes(MARKETS.default), "default không nằm trong danh sách");
  const thuoc = {};
  MARKETS.markets.forEach((m) => m.sections.forEach((sec) => {
    assert.ok(!thuoc[sec], "chuyên mục " + sec + " thuộc hai thị trường: " + thuoc[sec] + " và " + m.id);
    thuoc[sec] = m.id;
  }));
  const s2 = sbThiTruong();
  assert.strictEqual(s2.marketOfSection("uae-news"), "uae");
  ["trong-nuoc", "cafef", "cafebiz"].forEach((x) => assert.strictEqual(s2.marketOfSection(x), "vn", x));
  ["quoc-te", "mediastack", "chuyen-muc-la"].forEach((x) => assert.strictEqual(s2.marketOfSection(x), "", x));
});

test("viewData(): chỉ giữ tin của thị trường đang chọn, tin riêng trước tin chung, số tin tính lại", () => {
  const s2 = sbThiTruong("uae");
  const v = s2.viewData(NGAY_MAU);
  assert.deepStrictEqual(v.sections.map((x) => x.id), ["uae-news", "quoc-te"]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(v._n)), { sang: 1, chieu: 1 });
  assert.strictEqual(NGAY_MAU.sections.length, 4, "không được sửa dữ liệu gốc đã nạp");
  s2.state.market = "vn";
  const w = s2.viewData(NGAY_MAU);
  assert.deepStrictEqual(w.sections.map((x) => x.id), ["trong-nuoc", "cafef", "quoc-te"]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(w._n)), { sang: 2, chieu: 2 });
});

test("viewData(): show_global=false ẩn tin chung; không có cấu hình thì không lọc gì", () => {
  const s2 = sbThiTruong("uae");
  s2.state.markets[0].show_global = false;
  assert.deepStrictEqual(s2.viewData(NGAY_MAU).sections.map((x) => x.id), ["uae-news"]);
  const s3 = dungSandbox();                              // chưa nạp cấu hình (hoặc nạp lỗi)
  assert.strictEqual(s3.viewData(NGAY_MAU), NGAY_MAU, "không có thị trường thì phải trả nguyên dữ liệu");
});

test("demThiTruong(): đếm tin riêng từng thị trường, tôn trọng bộ lọc phiên", () => {
  const s2 = sbThiTruong("uae");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(s2.demThiTruong(NGAY_MAU))), { uae: 1, vn: 3 });
  s2.state.ed = "sang";
  assert.deepStrictEqual(JSON.parse(JSON.stringify(s2.demThiTruong(NGAY_MAU))), { uae: 1, vn: 2 });
});

test("demKhuVuc()/viewData(): lọc và đếm theo thị trường UAE và Việt Nam", () => {
  const uae = sbThiTruong("uae");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(uae.demKhuVuc(NGAY_MAU))), { dom: 1, intl: 1 });
  uae.state.region = "dom";
  assert.deepStrictEqual(uae.viewData(NGAY_MAU).sections.map((x) => x.id), ["uae-news"]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(uae.viewData(NGAY_MAU)._n)), { sang: 1, chieu: 0 });
  uae.state.region = "intl";
  assert.deepStrictEqual(uae.viewData(NGAY_MAU).sections.map((x) => x.id), ["quoc-te"]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(uae.viewData(NGAY_MAU)._n)), { sang: 0, chieu: 1 });

  const vn = sbThiTruong("vn");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(vn.demKhuVuc(NGAY_MAU))), { dom: 3, intl: 1 });
  vn.state.region = "dom";
  assert.deepStrictEqual(vn.viewData(NGAY_MAU).sections.map((x) => x.id), ["trong-nuoc", "cafef"]);
  vn.state.region = "intl";
  assert.deepStrictEqual(vn.viewData(NGAY_MAU).sections.map((x) => x.id), ["quoc-te"]);
  vn.state.ed = "sang";
  assert.deepStrictEqual(JSON.parse(JSON.stringify(vn.demKhuVuc(NGAY_MAU))), { dom: 2, intl: 0 });

  // URL cũ chỉ có r=dom|intl dùng phân loại lịch sử trên toàn bộ dữ liệu.
  uae.state.legacyRegion = true; uae.state.region = "intl";
  assert.deepStrictEqual(JSON.parse(JSON.stringify(uae.demKhuVuc(NGAY_MAU))), { dom: 3, intl: 2 });
  assert.deepStrictEqual(uae.viewData(NGAY_MAU).sections.map((x) => x.id), ["uae-news", "quoc-te"]);
});

test("readMarket(): ưu tiên ?m=, rồi liên kết cũ ?r=, rồi lựa chọn đã nhớ, rồi mặc định", () => {
  const s2 = sbThiTruong("");
  const doc = (q) => s2.readMarket(new URLSearchParams(q));
  assert.strictEqual(doc("m=vn"), "vn");
  assert.strictEqual(doc("m=uae&r=dom"), "uae", "?m= phải thắng ?r=");
  assert.strictEqual(doc("r=dom"), "vn", "liên kết cũ Trong nước -> Việt Nam");
  assert.strictEqual(doc("r=intl"), "uae", "liên kết cũ Quốc tế -> UAE");
  assert.strictEqual(doc("m=khong-co"), "uae", "id lạ -> mặc định");
  assert.strictEqual(doc(""), "uae", "không gì cả -> mặc định của cấu hình");
  s2.localStorage = { getItem: (k) => (k === "market" ? "vn" : null), setItem() {} };
  assert.strictEqual(doc(""), "vn", "lựa chọn đã nhớ");
  assert.strictEqual(doc("m=uae"), "uae", "?m= vẫn thắng lựa chọn đã nhớ");
  s2.localStorage = { getItem: () => "da-xoa", setItem() {} };
  assert.strictEqual(doc(""), "uae", "lựa chọn đã nhớ không còn hợp lệ -> mặc định");
  assert.strictEqual(dungSandbox().readMarket(new URLSearchParams("m=vn")), "", "không có cấu hình -> không thị trường");
});

test("marketHref(): đổi thị trường, giữ ngày/phiên/ngôn ngữ, bỏ lọc chuyên mục và tham số cũ", () => {
  const s2 = sbThiTruong("uae");
  s2.location.hash = "#d=2026-12-07&e=sang&s=uae-news&r=intl&m=uae&l=en";
  assert.strictEqual(s2.marketHref("vn"), "#d=2026-12-07&e=sang&m=vn&l=en");
  s2.state.days = ["2026-12-09", "2026-12-07"];
  s2.location.hash = "";
  assert.strictEqual(s2.marketHref("vn"), "#d=2026-12-09&m=vn&l=en", "trang chủ -> ngày mới nhất");
});

test("regionHref()/dayHref(): giữ thị trường và khu vực khi chuyển ngày/phiên", () => {
  const s2 = sbThiTruong("uae");
  s2.location.hash = "#d=2026-12-07&e=sang&s=uae-news&r=intl&m=uae&l=en";
  const href = s2.regionHref("2026-12-08", "dom");
  const p = new URLSearchParams(href.slice(1));
  assert.strictEqual(p.get("d"), "2026-12-08");
  assert.strictEqual(p.get("e"), "sang");
  assert.strictEqual(p.get("s"), "uae-news");
  assert.strictEqual(p.get("m"), "uae", "liên kết khu vực phải giữ thị trường");
  assert.strictEqual(p.get("r"), "dom");
  assert.strictEqual(p.get("l"), "en");
  assert.strictEqual(s2.regionHref("2026-12-08", "").includes("r="), false, "Tất cả phải xóa bộ lọc khu vực");

  s2.state.ed = ""; s2.state.sec = ""; s2.state.market = "uae"; s2.state.region = "dom"; s2.state.lang = "en";
  assert.strictEqual(s2.dayHref("2026-12-07"), "#d=2026-12-07&m=uae&r=dom&l=en");
});

test("dayHref() mang theo thị trường đang chọn; không có thì giữ dạng cũ", () => {
  const s2 = dungSandbox();
  s2.state.ed = ""; s2.state.sec = "";
  assert.strictEqual(s2.dayHref("2026-12-07"), "#d=2026-12-07&l=en");
  s2.state.market = "vn";
  assert.strictEqual(s2.dayHref("2026-12-07"), "#d=2026-12-07&m=vn&l=en");
  s2.state.lang = "vi";
  assert.strictEqual(s2.dayHref("2026-12-07"), "#d=2026-12-07&m=vn&l=vi");
});

test("marketBar(): mỗi thị trường một nút có cờ, tên theo ngôn ngữ, số tin; chỉ nút đang chọn có aria-current", () => {
  const s2 = sbThiTruong("vn", "vi");
  const out = s2.marketBar({ uae: 9, vn: 115 });
  assert.strictEqual((out.match(/class="mkt"/g) || []).length, 2, "phải có đúng 2 nút");
  assert.strictEqual((out.match(/aria-current="page"/g) || []).length, 1);
  assert.ok(/data-market="vn"[^>]*aria-current="page"/.test(out), "Việt Nam phải đang chọn");
  assert.ok(/<img class="mkt__flag" src="assets\/flags\/ae\.svg" alt=""/.test(out), "thiếu cờ UAE (alt rỗng vì đã có chữ)");
  assert.ok(/src="assets\/flags\/vn\.svg"/.test(out), "thiếu cờ Việt Nam");
  assert.ok(/>Việt Nam</.test(out) && />UAE</.test(out), "nhãn tiếng Việt sai");
  assert.ok(/class="mkt__n num">115</.test(out) && /class="mkt__n num">9</.test(out), "thiếu số tin");
  assert.ok(/role="group"/.test(out) && /aria-label="Thị trường"/.test(out), "thiếu ngữ nghĩa nhóm");
  const en = sbThiTruong("uae", "en").marketBar(null);
  assert.ok(/>Vietnam</.test(en) && !/mkt__n num/.test(en), "tiếng Anh: nhãn 'Vietnam', không số khi chưa có dữ liệu");
  assert.strictEqual(dungSandbox().marketBar({}), "", "không có thị trường thì không dựng thanh");
});

test("nền thị trường: chọn ảnh theo màn hình, màu dự phòng an toàn", () => {
  const s2 = sbThiTruong("uae");
  const uae = s2.state.markets[0];
  assert.strictEqual(s2.bgImageFor(uae), "assets/backgrounds/uae.jpg");
  s2.window.matchMedia = () => ({ matches: true });
  assert.strictEqual(s2.bgImageFor(uae), "assets/backgrounds/uae-m.jpg", "màn hình nhỏ dùng ảnh nhẹ hơn");
  const khongMobile = { background: { image: "a.jpg" } };
  assert.strictEqual(s2.bgImageFor(khongMobile), "a.jpg", "không có ảnh mobile thì dùng ảnh chính");
  assert.strictEqual(s2.bgImageFor({}), "");
  assert.ok(/^linear-gradient\(160deg, #0B2B45, #C9A66B\)$/.test(s2.bgGradient(uae)));
  // giá trị lạ (có thể chèn CSS) bị bỏ, quay về màu theo token
  const doc = s2.bgGradient({ background: { fallback: ["red; background:url(x)", "#fff"] } });
  assert.ok(!/url|red/.test(doc) && /var\(--color-surface-alt\)/.test(doc), "màu dự phòng phải được kiểm tra: " + doc);
});

test("renderDay(): chỉ hiện tin của thị trường đang chọn; thanh thị trường có số tin của cả hai", async () => {
  const s2 = sbThiTruong("uae");
  s2.state.days = ["2026-12-20"]; s2.state.info["2026-12-20"] = { count: 5, editions: ["sang", "chieu"] };
  s2.state.cache["2026-12-20"] = JSON.parse(JSON.stringify(NGAY_MAU));
  s2.state.sec = ""; s2.state.ed = "";
  await s2.renderDay("2026-12-20");
  let main = s2.$nodes.get("main").innerHTML;
  assert.ok(/UAE 1/.test(main) && /G 1/.test(main), "UAE phải hiện tin UAE và tin chung");
  assert.ok(!/VN 1|VN 3/.test(main), "UAE không được lẫn tin Việt Nam");
  assert.ok(main.indexOf("UAE 1") < main.indexOf("G 1"), "tin riêng của thị trường phải đứng trước tin chung");
  const bar = s2.$nodes.get("marketbarinner").innerHTML;
  assert.ok(/class="mkt__n num">1</.test(bar) && /class="mkt__n num">3</.test(bar), "thanh thị trường phải báo 1 (UAE) và 3 (VN)");
  assert.ok(/class="quick/.test(s2.$nodes.get("quicks").innerHTML) && !/CafeF/.test(s2.$nodes.get("quicks").innerHTML), "lọc nhanh cũng chỉ theo thị trường");
  s2.state.market = "vn";
  await s2.renderDay("2026-12-20");
  main = s2.$nodes.get("main").innerHTML;
  assert.ok(/VN 1/.test(main) && /VN 3/.test(main) && !/UAE 1/.test(main), "Việt Nam chỉ hiện tin Việt Nam");
  assert.ok(/<span class="segment__n num">4<\/span>/.test(main), "nút 'Cả ngày' phải đếm theo thị trường (3 VN + 1 chung)");
});

test("renderDay(): thanh kết hợp lọc đúng UAE và Việt Nam, vẫn giữ thanh thị trường", async () => {
  const s2 = sbThiTruong("uae", "en");
  s2.state.days = ["2026-12-20"]; s2.state.info["2026-12-20"] = { count: 5, editions: ["sang", "chieu"] };
  s2.state.cache["2026-12-20"] = JSON.parse(JSON.stringify(NGAY_MAU));
  s2.state.sec = ""; s2.state.ed = ""; s2.state.region = "intl";
  await s2.renderDay("2026-12-20");
  let main = s2.$nodes.get("main").innerHTML;
  assert.ok(/G 1/.test(main) && !/UAE 1|VN 1|VN 3/.test(main), "UAE + Quốc tế chỉ phải hiện tin chung");
  assert.ok(/class="regions"/.test(main) && /International<span class="rseg__n num">1</.test(main), "thiếu số tin Quốc tế của UAE");
  assert.ok(/m=uae&amp;r=intl/.test(main), "liên kết khu vực phải giữ m=uae");
  assert.ok(/class="mkt"/.test(s2.$nodes.get("marketbarinner").innerHTML), "thanh UAE/Vietnam ở header bị mất");

  s2.state.market = "vn"; s2.state.region = "dom";
  await s2.renderDay("2026-12-20");
  main = s2.$nodes.get("main").innerHTML;
  assert.ok(/VN 1/.test(main) && /VN 3/.test(main) && !/UAE 1|G 1/.test(main), "Việt Nam + Trong nước chỉ phải hiện tin riêng");
  assert.ok(/Domestic<span class="rseg__n num">3</.test(main), "thiếu số tin Trong nước của Việt Nam");
  assert.ok(/<span class="segment__n num">3<\/span>/.test(main), "số phiên phải theo khu vực đang chọn");
});

test("renderDay(): thị trường chưa có tin -> thông báo rõ, gợi ý chuyển thị trường", async () => {
  const s2 = sbThiTruong("uae", "en");
  const rong = JSON.parse(JSON.stringify(NGAY_MAU));
  rong.sections = rong.sections.filter((x) => x.id === "trong-nuoc");
  rong._n = { sang: 1, chieu: 1 };
  s2.state.days = ["2026-12-20"]; s2.state.info["2026-12-20"] = { count: 2 };
  s2.state.cache["2026-12-20"] = rong;
  s2.state.sec = ""; s2.state.ed = "";
  s2.state.markets[0].show_global = false;
  await s2.renderDay("2026-12-20");
  const main = s2.$nodes.get("main").innerHTML;
  assert.ok(/No United Arab Emirates stories in this edition/.test(main), "thiếu thông báo thị trường trống");
  assert.ok(/href="#[^"]*m=vn/.test(main), "thiếu gợi ý chuyển sang thị trường khác");
});

test("renderDay(): thị trường chưa có tin riêng nhưng có tin chung -> ghi chú ngắn phía trên", async () => {
  const s2 = sbThiTruong("uae", "en");
  const d = JSON.parse(JSON.stringify(NGAY_MAU));
  d.sections = d.sections.filter((x) => x.id !== "uae-news");
  s2.state.days = ["2026-12-20"]; s2.state.info["2026-12-20"] = { count: 4 };
  s2.state.cache["2026-12-20"] = d;
  s2.state.sec = ""; s2.state.ed = "";
  await s2.renderDay("2026-12-20");
  const main = s2.$nodes.get("main").innerHTML;
  assert.ok(/class="marketnote"/.test(main) && /No United Arab Emirates stories in this edition/.test(main), "thiếu ghi chú");
  assert.ok(/G 1/.test(main) && !/VN 1/.test(main), "vẫn phải hiện tin chung, không lẫn tin Việt Nam");
  s2.state.market = "vn";
  await s2.renderDay("2026-12-20");
  assert.ok(!/class="marketnote"/.test(s2.$nodes.get("main").innerHTML), "Việt Nam có tin riêng thì không cần ghi chú");
});

test("cấu trúc trang: nền nằm sau nội dung và không che bản tin; thanh thị trường nằm trong header", () => {
  const bgPos = html.indexOf('id="marketbg"'), headerPos = html.indexOf('<header class="masthead">');
  assert.ok(bgPos > 0 && bgPos < headerPos, "lớp nền phải đứng đầu body");
  assert.ok(/id="marketbg"[^>]*aria-hidden="true"/.test(html), "lớp nền phải ẩn với trình đọc màn hình");
  assert.strictEqual((html.match(/class="marketbg__img"/g) || []).length, 2, "cần 2 lớp ảnh để crossfade");
  assert.ok(/class="marketbg__core"/.test(html) && /\.marketbg__core\s*\{[^}]*mask-image/.test(css), "thiếu dải phủ đậm ở giữa cột đọc");
  const bg = (css.match(/\.marketbg\s*\{[^}]*\}/) || [""])[0];
  assert.ok(/position:\s*fixed/.test(bg) && /z-index:\s*-1/.test(bg) && /pointer-events:\s*none/.test(bg),
    "nền phải fixed, z-index âm và không nhận chuột: " + bg);
  assert.ok(/\.marketbg__scrim\s*\{[^}]*background:\s*var\(--color-bg\)/.test(css), "lớp phủ phải dùng màu nền của giao diện (sáng/tối)");
  assert.ok(/\.marketbg__img\s*\{[^}]*transition:\s*opacity/.test(css), "thiếu crossfade");
  assert.ok(/prefers-reduced-motion[^}]*\{\s*\.marketbg__img\s*\{\s*transition:\s*none/.test(css), "phải tắt crossfade khi giảm chuyển động");
  assert.ok(/@media print[\s\S]*\.marketbg/.test(css), "khi in phải ẩn nền");
  const hdr = html.slice(headerPos, html.indexOf("</header>"));
  assert.ok(/id="marketbar"/.test(hdr) && hdr.indexOf('id="marketbar"') < hdr.indexOf('id="ticker"'), "thanh thị trường nằm trong header, trước dải chỉ báo");
  assert.ok(!/class="regionpick"|data-region=/.test(html), "trường Khu vực cũ trong bảng lọc phải được gỡ");
  assert.ok(/class="regions"/.test(html) && /lbl_region/.test(html), "thanh khu vực mới phải có nhãn truy cập");
  assert.ok(/--dur-bg:/.test(tokens), "thiếu token thời lượng chuyển nền");
});

test("cờ và cấu hình thị trường: tệp tồn tại, SVG hợp lệ, không có script", () => {
  MARKETS.markets.forEach((m) => {
    assert.ok(fs.existsSync(path.join(DOCS, m.flag)), "thiếu cờ " + m.flag);
    const svg = fs.readFileSync(path.join(DOCS, m.flag), "utf8");
    assert.ok(/^<svg[^>]+viewBox="/.test(svg.trim()), "cờ không phải SVG hợp lệ: " + m.flag);
    assert.ok(!/<script|onload=|href="http/i.test(svg), "SVG không được chứa script hay liên kết ngoài");
  });
});

/* --- 6. Nhãn S/C trong lịch sử bản tin --- */
test("index.json: mọi ngày có ed_counts khớp dữ liệu thật", () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  let lech = [];
  idx.days.forEach((ngay) => {
    assert.ok(ngay.ed_counts, "thiếu ed_counts ở " + ngay.date);
    const f = path.join(DOCS, "data", ngay.date + ".json");
    if (!fs.existsSync(f)) return;
    const data = JSON.parse(fs.readFileSync(f, "utf8"));
    let sang = 0, chieu = 0;
    (data.sections || []).forEach((sec) => (sec.items || []).forEach((it) => {
      if (it.ed === "sang") sang++; else if (it.ed === "chieu") chieu++;
    }));
    if (ngay.ed_counts.sang !== sang || ngay.ed_counts.chieu !== chieu) lech.push(ngay.date);
  });
  assert.deepStrictEqual(lech, [], "ed_counts lệch với tệp dữ liệu ở: " + lech.join(", "));
});

test("lịch sử bản tin: mỗi ngày có 2 nhãn S/C kèm chú thích", () => {
  const s2 = dungSandbox();
  s2.state.lang = "vi"; s2.state.region = ""; s2.state.ed = "";
  s2.state.days = ["2026-12-08", "2026-12-07"];
  s2.state.info = {
    "2026-12-08": { count: 70, editions: ["sang"], ed_counts: { sang: 70, chieu: 0 } },
    "2026-12-07": { count: 127, editions: ["sang", "chieu"], ed_counts: { sang: 65, chieu: 62 } },
  };
  s2.renderSide();
  const html2 = s2.$nodes.get("sidelist").innerHTML;
  assert.strictEqual((html2.match(/<span class="edbadge[ "]/g) || []).length, 4, "mỗi ngày phải có 2 nhãn");
  const rows = html2.split('<a class="dayrow');
  const r08 = rows.filter((x) => /08\/12/.test(x))[0];
  const r07 = rows.filter((x) => /07\/12/.test(x))[0];
  assert.ok(/class="edbadge is-on" title="[^"]*sáng/.test(r08), "08/12 phải bật nhãn S");
  assert.ok(/class="edbadge" title="[^"]*chiều/.test(r08), "08/12 phải mờ nhãn C");
  assert.strictEqual((r07.match(/class="edbadge is-on"/g) || []).length, 2, "07/12 phải bật cả S và C");
  assert.ok(/Đã có tin buổi sáng/.test(r08) && /Chưa có tin buổi chiều/.test(r08), "chú thích tiếng Việt chưa đúng");
});

test("nhãn S/C đổi sang M/A khi xem tiếng Anh", () => {
  const s2 = dungSandbox();
  s2.state.lang = "en"; s2.state.region = ""; s2.state.ed = ""; s2.state.days = ["2026-12-08"];
  s2.state.info = { "2026-12-08": { count: 70, editions: ["sang"], ed_counts: { sang: 70, chieu: 0 } } };
  s2.renderSide();
  const h2 = s2.$nodes.get("sidelist").innerHTML;
  assert.ok(/>M</.test(h2) && />A</.test(h2), "nhãn phải là M/A: " + h2.slice(0, 400));
  assert.ok(/Morning edition available/.test(h2), "thiếu chú thích tiếng Anh");
  assert.ok(/No afternoon edition yet/.test(h2), "thiếu chú thích 'chưa có' tiếng Anh");
});

test("nhãn S/C dùng màu theo token, không viết mã màu trực tiếp", () => {
  const on = /\.edbadge\.is-on\s*\{([^}]*)\}/.exec(css);
  // quy tắc gốc: bắt đầu dòng bằng chính .edbadge (bỏ qua biến thể .history__legend .edbadge)
  const off = /(?:^|\n)\s*\.edbadge\s*\{([^}]*)\}/.exec(css);
  assert.ok(on && off, "thiếu khai báo .edbadge");
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(on[1]), "nhãn bật không được viết màu trực tiếp");
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(off[1]), "nhãn mờ không được viết màu trực tiếp");
  assert.ok(/border-style:\s*dashed|border:\s*1px dashed/.test(off[1]), "nhãn chưa có tin phải viền nét đứt");
});

test("lịch sử bản tin: cột S/C thẳng hàng — dot và count luôn giữ chỗ ở mọi hàng", () => {
  // Nguyên nhân cũ: meta canh phải mà dot chỉ hiện khi có PDF EN, count 2–3 chữ số → cột S/C xô lệch.
  const s2 = dungSandbox();
  s2.state.lang = "vi"; s2.state.region = ""; s2.state.ed = "";
  s2.state.days = ["2026-12-08", "2026-12-07", "2026-12-06"];
  s2.state.info = {
    // không có PDF EN/Song ngữ → dot phải ẩn nhưng VẪN giữ chỗ
    "2026-12-08": { count: 70, editions: ["sang"], ed_counts: { sang: 70, chieu: 0 } },
    "2026-12-07": { count: 127, editions: ["sang", "chieu"], ed_counts: { sang: 65, chieu: 62 } },
    "2026-12-06": { count: 5, editions: ["chieu"], ed_counts: { sang: 0, chieu: 5 } },
  };
  s2.renderSide();
  const html2 = s2.$nodes.get("sidelist").innerHTML;
  const rows = html2.split('<a class="dayrow');
  rows.shift();
  assert.strictEqual(rows.length, 3, "cần đúng 3 hàng ngày");
  rows.forEach((r, i) => {
    assert.strictEqual((r.match(/class="dayrow__dot/g) || []).length, 1,
      `hàng ${i}: mỗi hàng phải có đúng 1 chỗ dot (kể cả khi ẩn)`);
    assert.strictEqual((r.match(/<span class="edbadge[ "]/g) || []).length, 2,
      `hàng ${i}: mỗi hàng phải có đủ 2 nhãn S/C`);
    assert.ok(/class="dayrow__count num"/.test(r), `hàng ${i}: thiếu ô count`);
  });
  assert.ok(/dayrow__dot--off/.test(html2), "hàng chưa có PDF song ngữ phải dùng dot ẩn giữ chỗ");
  const count = /\.dayrow__count\s*\{([^}]*)\}/.exec(css);
  assert.ok(count && /min-width:\s*3ch/.test(count[1]), "ô count phải min-width 3ch để cột S/C không xô lệch");
  const dotOff = /\.dayrow__dot--off\s*\{([^}]*)\}/.exec(css);
  assert.ok(dotOff && /visibility:\s*hidden/.test(dotOff[1]), "thiếu rule .dayrow__dot--off giữ chỗ dot");
});

/* --- 7. Song ngữ đầy đủ cho các phần mới --- */
test("mọi nhãn mới của vòng 13 có đủ bản VI và EN", () => {
  const can = ["lbl_market", "market_empty_text", "ed_s", "ed_c", "ed_s_full", "ed_c_full",
    "ed_yes_s", "ed_no_s", "ed_yes_c", "ed_no_c", "archive_ed_legend"];
  can.forEach((k) => {
    assert.ok(typeof sb.I18N.vi[k] === "string" && sb.I18N.vi[k].length, "thiếu bản VI cho " + k);
    assert.ok(typeof sb.I18N.en[k] === "string" && sb.I18N.en[k].length, "thiếu bản EN cho " + k);
  });
  assert.strictEqual(sb.I18N.en.tagline, "Economy · Finance · Corporate News", "phụ đề EN sai câu brief");
  assert.ok(/Tin kinh tế · tài chính · doanh nghiệp/.test(sb.I18N.vi.tagline), "phụ đề VI bị đổi");
  assert.strictEqual(sb.I18N.en.ed_s, "M");
  assert.strictEqual(sb.I18N.en.ed_c, "A");
  assert.strictEqual(sb.I18N.vi.ed_s, "S");
  assert.strictEqual(sb.I18N.vi.ed_c, "C");
});

/* --- 8. Token màu cho các giá trị hex của brief --- */
test("các mã màu của brief được khai báo thành token, không rải trong CSS", () => {
  const can = { "--border-hover": "#CBD5E1", "--border-strong": "#94A3B8", "--color-fill-hover": "#F1F5F9" };
  Object.keys(can).forEach((k) => {
    const m = new RegExp("\\n\\s*" + k + ":\\s*([^;]+);").exec(tokens) || new RegExp(k + ":\\s*([^;]+);").exec(tokens);
    assert.ok(m, "thiếu token " + k);
    assert.strictEqual(m[1].trim().toUpperCase(), can[k], "token " + k + " sai giá trị: " + m[1]);
  });
  ["#CBD5E1", "#94A3B8", "#F1F5F9"].forEach((hex) => {
    assert.ok(tokens.toUpperCase().includes(hex), "mã màu " + hex + " phải được khai báo trong design-tokens.css");
    assert.ok(!new RegExp(hex, "i").test(css), "mã màu " + hex + " không được viết trực tiếp trong index.html");
  });
});

/* ================= 6e. Chip lọc: không làm trang nhảy khi đổi phiên ================= */
test("chọn phiên không sinh chip 'Phiên cập nhật' (tránh trang nhảy)", () => {
  const s2 = dungSandbox();
  s2.state.ed = "sang"; s2.state.sec = ""; s2.location.hash = "#d=2026-12-08&e=sang";
  s2.renderChips();
  assert.strictEqual(s2.$nodes.get("chips").innerHTML, "", "phiên đang chọn không được hiện thành chip");
  assert.strictEqual(s2.$nodes.get("filtercount").textContent, "0");
  assert.strictEqual(s2.$nodes.get("filtercount").hidden, true, "huy hiệu bộ lọc phải ẩn khi không có chip");
});

test("bộ lọc chuyên mục và từ khóa vẫn hiện chip như trước", () => {
  const s2 = dungSandbox();
  s2.state.ed = "sang"; s2.state.sec = "quoc-te";
  s2.location.hash = "#d=2026-12-08&e=sang&s=quoc-te&q=lai%20suat";
  s2.renderChips();
  const html2 = s2.$nodes.get("chips").innerHTML;
  assert.strictEqual((html2.match(/class="chip"/g) || []).length, 2, "phải có chip nguồn + chip từ khóa: " + html2);
  assert.ok(/data-chip="sec"/.test(html2) && /data-chip="q"/.test(html2));
  assert.ok(!/data-chip="ed"/.test(html2), "không còn chip phiên");
  assert.strictEqual(s2.$nodes.get("filtercount").textContent, "2");
});

test("CSS: thanh chip tự ẩn khi rỗng", () => {
  assert.ok(/\.chipsbar:not\(:has\(\.chip\)\)\s*\{\s*display:\s*none/.test(css), "thiếu quy tắc ẩn thanh chip rỗng");
});

/* ================= 6f. Sidebar: chú giải nhãn phiên không xuống dòng ================= */
test("chú giải S/C nằm dưới tiêu đề sidebar, ép một dòng", () => {
  const head = /<div class="history__head">([\s\S]*?)<\/div>\s*<div class="history__list"/.exec(html);
  assert.ok(head, "thiếu khối đầu sidebar");
  assert.ok(/<div class="history__titles">[\s\S]*history__title[\s\S]*history__legend[\s\S]*<\/div>/.test(head[1]),
    "tiêu đề và chú giải phải nằm trong cùng một khối xếp dọc");
  const lg = /\.history__legend\s*\{([^}]*)\}/.exec(css);
  assert.ok(lg, "thiếu .history__legend");
  assert.ok(/white-space:\s*nowrap/.test(lg[1]), "chú giải phải ép một dòng");
  assert.ok(/display:\s*flex/.test(lg[1]), "chú giải phải xếp hàng ngang");
  assert.ok(/\.history__title\s*\{[^}]*white-space:\s*nowrap/.test(css), "tiêu đề sidebar không được tự xuống dòng");
});

test("chú giải đúng nhãn ở cả hai ngôn ngữ, có màu riêng cho từng phiên", () => {
  const bo = (s) => String(s).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  assert.strictEqual(bo(sb.I18N.vi.archive_ed_legend), "S sáng · C chiều");
  assert.strictEqual(bo(sb.I18N.en.archive_ed_legend), "M morning · A afternoon");
  assert.ok(/data-i18n-html="archive_ed_legend"/.test(html), "chú giải phải dịch được (kèm nhãn tô màu)");
  ["vi", "en"].forEach((l) => {
    assert.ok(/edbadge--sang/.test(sb.I18N[l].archive_ed_legend), "thiếu nhãn sáng ở bản " + l);
    assert.ok(/edbadge--chieu/.test(sb.I18N[l].archive_ed_legend), "thiếu nhãn chiều ở bản " + l);
  });
});

test("hai màu nhãn phiên là token, tương phản ≥ 4.5:1", () => {
  const lay = (k) => (new RegExp("--" + k + ":\\s*(#[0-9A-Fa-f]{6})").exec(tokens) || [])[1];
  [["color-pill-morning-ink", "color-pill-morning-bg"], ["color-pill-afternoon-ink", "color-pill-afternoon-bg"]]
    .forEach(([ink, bg]) => {
      const fg = lay(ink), bk = lay(bg);
      assert.ok(fg && bk, "thiếu token " + ink + " / " + bg);
      assert.ok(contrast(fg, bk) >= 4.5, ink + " chỉ đạt " + contrast(fg, bk).toFixed(2) + ":1");
      assert.ok(contrast(fg, "#FFFFFF") >= 4.5, ink + " không đủ tương phản trên nền trắng");
    });
  assert.ok(/\.legend__ed \.edbadge\.is-on\.edbadge--sang\s*\{[^}]*color:\s*var\(--color-pill-morning-ink\)/.test(css),
    "nhãn sáng phải dùng token màu");
  assert.ok(/\.legend__ed \.edbadge\.is-on\.edbadge--chieu\s*\{[^}]*color:\s*var\(--color-pill-afternoon-ink\)/.test(css),
    "nhãn chiều phải dùng token màu");
});

test("chế độ song ngữ: hai cột neo tiêu đề vào cùng một đường kẻ", () => {
  const m = /\.story--bi \.story__meta\s*\{([^}]*)\}/.exec(css);
  assert.ok(m, "thiếu quy tắc nhãn cho chế độ song ngữ");
  assert.ok(/min-height:\s*calc\(\s*2 \* var\(--text-xs\)/.test(m[1]),
    "khối nhãn phải chừa sẵn 2 dòng để tiêu đề hai cột cùng bắt đầu");
  assert.ok(/align-content:\s*flex-start/.test(m[1]), "nhãn phải dồn lên đầu khối");

  // Tiêu đề ngắn được kéo cao bằng tiêu đề dài -> tóm tắt thẳng hàng
  assert.ok(/\.story__headline\s*\{[^}]*min-height:\s*calc\(var\(--bi-head-lines, 1\)/.test(css),
    "tiêu đề phải cao bằng tiêu đề dài nhất của cặp");
  // Footer luôn ở đáy thẻ -> hai cột không lệch nhau ở cuối
  assert.ok(/\.story__col \.story__footer\s*\{\s*margin-top:\s*auto/.test(css),
    "footer phải dồn xuống đáy thẻ");
});

test("không in lặp dòng nhóm chuyên mục trong nội dung", () => {
  assert.ok(!/html \+= '<div class="group">'/.test(script), "không được sinh dòng nhóm lặp lại eyebrow");
  assert.ok(/class="sec__eyebrow"/.test(script), "eyebrow của từng chuyên mục vẫn phải còn");
});

/* ================= 7. Toàn vẹn tệp & dữ liệu ================= */
test("index.json: ngày mới nhất có đủ vi/en/bilingual", () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const ngay = idx.days[0];
  const langs = new Set();
  Object.values(ngay.reports || {}).forEach((theoPhien) => Object.keys(theoPhien).forEach((l) => langs.add(l)));
  ["vi", "en", "bilingual"].forEach((l) => assert.ok(langs.has(l), "thiếu bản " + l));
});

test("mọi tệp PDF khai báo trong index.json đều tồn tại (hoặc có trong kho lạnh)", () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  let n = 0;
  const so = docSoKhoLanh();
  // Đã chuyển sang kho lạnh (GitHub Release) thì không cần file trong docs/pdf
  const daLuuTru = new Set();
  Object.entries(so.da_luu_tru || {}).forEach(([thang, muc]) =>
    (muc.ngay || []).forEach((d) => (muc.file || []).forEach((f) => daLuuTru.add("pdf/" + f))));

  idx.days.forEach((ngay) => {
    Object.values(ngay.reports || {}).forEach((theoPhien) => Object.values(theoPhien).forEach((p) => {
      n++;
      assert.ok(/^pdf\/[\w.-]+\.pdf$/.test(p), "đường dẫn lạ: " + p);
      const coFile = fs.existsSync(path.join(DOCS, p));
      assert.ok(coFile || daLuuTru.has(p),
        "tệp " + p + " không có trong docs/pdf và cũng không có trong sổ kho lạnh");
    }));
  });
  assert.ok(n > 0);
  // Ngược lại: mọi file còn trong docs/pdf phải được index nhắc tới
  const trongIndex = new Set();
  idx.days.forEach((ngay) => Object.values(ngay.reports || {}).forEach((theoPhien) =>
    Object.values(theoPhien).forEach((p) => trongIndex.add(p))));
  const thua = (fs.existsSync(path.join(DOCS, "pdf")) ? fs.readdirSync(path.join(DOCS, "pdf")) : []).filter((f) => f.endsWith(".pdf"))
    .map((f) => "pdf/" + f).filter((p) => !trongIndex.has(p));
  assert.deepStrictEqual(thua.slice(0, 5), [], "PDF có trong thư mục nhưng index không nhắc tới");
});

test("sổ kho lạnh trên đĩa: ngày đã lưu trữ vẫn hiện 3 nút Lưu trữ dù index báo reports rỗng", () => {
  // Lỗi thật 08/12: docs/data/index.json có những ngày reports: {} (đã dọn PDF) nhưng PDF
  // vẫn nằm trong kho lạnh. Nếu pdfCard() phụ thuộc reports thì web lại hiện "Not available".
  const so = docSoKhoLanh();
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const s = dungSandbox();
  s.setKhoLanh(so.da_luu_tru || {});
  const thang = Object.keys(so.da_luu_tru || {})[0];
  if (!thang) return; // kho còn trống thì bỏ qua
  const ngay = so.da_luu_tru[thang].ngay[0];

  // dựng lại đúng trạng thái index cho ngày đó (reports có thể rỗng)
  const muc = idx.days.find((d) => d.date === ngay) || { date: ngay, editions: [], reports: {}, pdfs: {} };
  s.state.info[ngay] = JSON.parse(JSON.stringify(muc));

  const cho = s.pdfCho(ngay);
  assert.deepStrictEqual(Object.keys(cho).sort(), ["bilingual", "en", "vi"], "thiếu bản PDF từ kho lạnh: " + ngay);
  Object.values(cho).forEach((x) => assert.ok(/^https:\/\/github\.com\/.+\/releases\/download\/.+\.pdf$/.test(x.href), "link tải sai: " + x.href));
  const card = s.pdfCard(ngay);
  assert.ok(!/is-na/.test(card), "vẫn còn ô 'Chưa có bản PDF' cho " + ngay);
  assert.strictEqual((card.match(/is-archive/g) || []).length, 3, "phải có đủ 3 nút Lưu trữ cho " + ngay);
});

test("ngôn ngữ mặc định là tiếng Anh; chỉ chuyển sang tiếng Việt khi người dùng chọn rõ", () => {
  const s = dungSandbox();
  assert.strictEqual(s.state.lang, "en", "trạng thái khởi tạo phải là en");
  assert.strictEqual(s.readLang(new URLSearchParams("")), "en", "không có tham số, không có lựa chọn đã lưu -> en");
  assert.strictEqual(s.readLang(new URLSearchParams("l=vi")), "vi");
  assert.strictEqual(s.readLang(new URLSearchParams("l=en")), "en");
  assert.strictEqual(s.readLang(new URLSearchParams("l=xx")), "en", "giá trị lạ -> mặc định en");
  s.localStorage = { getItem: (k) => (k === "lang" ? "vi" : null), setItem() {} };
  assert.strictEqual(s.readLang(new URLSearchParams("")), "vi", "người dùng đã chọn VI trước đó thì được nhớ");
  assert.strictEqual(s.readLang(new URLSearchParams("l=en")), "en", "tham số trên URL ưu tiên hơn lựa chọn đã lưu");
});

testAsync("mục UAE luôn đứng đầu trong ngày, các mục còn lại giữ nguyên thứ tự", async () => {
  const s = dungSandbox();
  const muc = (id, group) => ({ id, group, title: id, items: [{ title: id + " 1", link: "https://e.com/" + id, ed: "sang" }] });
  s.fetchJson = async () => ({ date: "2026-12-20", editions: { sang: { generated_at: "08:00" } },
    sections: [muc("trong-nuoc", "Trong nước"), muc("cafef", "Trong nước"), muc("uae-news", "Quốc tế"), muc("quoc-te", "Quốc tế")] });
  const d = await s.loadDay("2026-12-20");
  assert.deepStrictEqual(d.sections.map((x) => x.id), ["uae-news", "trong-nuoc", "cafef", "quoc-te"]);
  assert.strictEqual(s.takeawayItems(d, 1)[0].sec.id, "uae-news", "'Tóm tắt nhanh' phải mở đầu bằng tin UAE");
  // ngày không có mục UAE: thứ tự không đổi
  s.fetchJson = async () => ({ date: "2026-12-19", editions: { sang: {} }, sections: [muc("cafef", "Trong nước"), muc("quoc-te", "Quốc tế")] });
  const d2 = await s.loadDay("2026-12-19");
  assert.deepStrictEqual(d2.sections.map((x) => x.id), ["cafef", "quoc-te"]);
});

testAsync("trang ngày: tiêu đề mục UAE hiện nhãn 'UAE' thay vì 'Quốc tế'", async () => {
  const s = dungSandbox();
  s.fetch = fetchThat();
  s.state.lang = "vi";       // tiêu đề mục lấy nguyên văn từ dữ liệu để so thứ tự
  const muc = (id, group, title) => ({ id, group, title, items: [{ title: id, link: "https://e.com/" + id, ed: "sang", time: "20/12/2026 08:00", source: "Gulf News" }] });
  s.fetchJson = async () => ({ date: "2026-12-20", editions: { sang: { generated_at: "08:00" } },
    sections: [muc("trong-nuoc", "Trong nước", "VN"), muc("uae-news", "Quốc tế", "UAE top stories")] });
  s.state.days = ["2026-12-20"]; s.state.info["2026-12-20"] = { date: "2026-12-20" };
  s.state.sec = ""; s.state.ed = ""; s.state.region = "";
  await s.renderDay("2026-12-20");
  const out = s.$nodes.get("main").innerHTML;
  assert.ok(out.indexOf("UAE top stories") < out.indexOf(">VN<"), "mục UAE phải đứng trước mục trong nước");
  assert.ok(/sec__eyebrow">UAE</.test(out), "eyebrow của mục UAE phải là 'UAE'");
});

testAsync("renderDay() ngày đã dọn PDF vẫn hiện đủ 3 nút Lưu trữ trên cột phải", async () => {
  // Đúng kịch bản người dùng báo lỗi: mở trang của 04/10/2026 (PDF đã chuyển kho lạnh,
  // index.json reports: {}) — cột phải phải có 3 nút Lưu trữ, không được "Chưa có bản PDF".
  const so = docSoKhoLanh();
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const thang = Object.keys(so.da_luu_tru || {})[0];
  if (!thang) return;
  const ngay = so.da_luu_tru[thang].ngay[0];

  const s = dungSandbox();
  s.fetch = fetchThat();
  s.setKhoLanh(so.da_luu_tru);
  s.state.lang = "vi";
  s.state.days = idx.days.map((d) => d.date);
  idx.days.forEach((d) => { s.state.info[d.date] = d; });
  s.state.sec = ""; s.state.ed = "";
  await s.renderDay(ngay);
  const rail = s.$nodes.get("rail").innerHTML;
  assert.ok(/class="pdfcard/.test(rail), "thiếu khối PDF trong cột phải cho " + ngay);
  assert.strictEqual((rail.match(/is-archive/g) || []).length, 3, "phải có đủ 3 nút Lưu trữ cho " + ngay);
  assert.ok(!/is-na/.test(rail), "không được hiện 'Chưa có bản PDF' cho " + ngay);
  assert.ok(/releases\/download\/pdf-/.test(rail), "thiếu link tải từ kho lạnh");
});

test("mọi ngày trong sổ kho lạnh đều có mặt trong index.json", () => {
  // Nếu index.json thiếu ngày thì web không dựng được hàng ngày đó -> không có nút Lưu trữ.
  const so = docSoKhoLanh();
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  const co = new Set(idx.days.map((d) => d.date));
  const thieu = [];
  Object.values(so.da_luu_tru || {}).forEach((m) => (m.ngay || []).forEach((d) => { if (!co.has(d)) thieu.push(d); }));
  assert.deepStrictEqual(thieu, [], "index.json thiếu ngày đã lưu trữ");
});

test("index.json: mọi ngày đều có tệp dữ liệu tương ứng", () => {
  const idx = JSON.parse(fs.readFileSync(path.join(DOCS, "data", "index.json"), "utf8"));
  idx.days.forEach((d) => assert.ok(fs.existsSync(path.join(DOCS, "data", d.date + ".json")), "thiếu " + d.date + ".json"));
});

/* --- 9. Market Clock: vanilla component --- */
const marketClockScript = fs.readFileSync(path.join(DOCS, "market-clock.js"), "utf8");
const marketClockCss = fs.readFileSync(path.join(DOCS, "market-clock.css"), "utf8");

function chayMarketClock() {
  const names = ["flag", "market", "offset", "live", "local-time", "local-date", "utc-label", "utc-time", "utc-date"];
  const fields = {};
  names.forEach((name) => {
    fields[name] = {
      textContent: "", attrs: {},
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    };
  });
  const root = {
    hidden: true, attrs: { "aria-label": "Market clocks" },
    querySelector(sel) {
      const m = /^\[data-clock="([^"]+)"\]$/.exec(sel);
      return m ? fields[m[1]] || null : null;
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
  };
  const intervals = [];
  let nextId = 1;
  const window = {
    Intl,
    setInterval(fn, delay) {
      const item = { id: nextId++, fn, delay, cleared: false };
      intervals.push(item);
      return item.id;
    },
    clearInterval(id) {
      const item = intervals.find((x) => x.id === id);
      if (item) item.cleared = true;
    },
  };
  const document = {
    readyState: "complete",
    getElementById(id) { return id === "market-clock" ? root : null; },
    addEventListener() {},
  };
  const sandbox = { window, document, Intl, Date, console };
  vm.createContext(sandbox);
  vm.runInContext(marketClockScript, sandbox);
  return { api: window.DailyNewsMarketClock, root, fields, intervals };
}

test("Market Clock: config UAE/VN khai báo đúng IANA timezone, offset và cờ", () => {
  const uae = MARKETS.markets.find((m) => m.id === "uae");
  const vn = MARKETS.markets.find((m) => m.id === "vn");
  assert.strictEqual(uae.timeZone, "Asia/Dubai");
  assert.strictEqual(uae.utcOffset, "GMT+4");
  assert.strictEqual(uae.flag, "assets/flags/ae.svg");
  assert.strictEqual(vn.timeZone, "Asia/Ho_Chi_Minh");
  assert.strictEqual(vn.utcOffset, "GMT+7");
  assert.strictEqual(vn.flag, "assets/flags/vn.svg");
  assert.strictEqual(vn.label.vi, "Việt Nam");
});

test("Market Clock: snapshot đồng bộ giờ/ngày UAE, Việt Nam và UTC theo VI/EN", () => {
  const h = chayMarketClock();
  const at = new Date("2026-12-23T20:03:05Z");
  const uae = h.api.snapshot({ market: MARKETS.markets[0], lang: "en" }, at);
  assert.strictEqual(uae.localTime, "00:03:05");
  assert.strictEqual(uae.utcTime, "20:03:05");
  assert.strictEqual(uae.utcLabel, "UTC · GMT+0");
  assert.match(uae.localDate, /Thu/);
  assert.match(uae.utcDate, /Wed/);
  assert.strictEqual(uae.flag, "assets/flags/ae.svg");

  const vn = h.api.snapshot({ market: MARKETS.markets[1], lang: "vi" }, at);
  const vnEn = h.api.snapshot({ market: MARKETS.markets[1], lang: "en" }, at);
  assert.strictEqual(vn.localTime, "03:03:05");
  assert.strictEqual(vn.utcTime, "20:03:05");
  assert.strictEqual(vn.marketName, "Việt Nam · HCM");
  assert.strictEqual(vnEn.marketName, "Vietnam · HCM");
  assert.match(vn.localDate, /Thứ Năm/);
  assert.match(vn.utcDate, /Thứ Tư/);
  assert.strictEqual(vn.liveLabel, "TRỰC TIẾP");
  assert.strictEqual(vn.flag, "assets/flags/vn.svg");
  h.api.destroy();
});

test("Market Clock: render ghi đúng trường, cờ và chỉ tạo một timer 1000ms", () => {
  const h = chayMarketClock();
  const at = new Date("2026-12-23T20:03:05Z");
  h.api.update({ market: MARKETS.markets[0], lang: "en" }, at);
  assert.strictEqual(h.root.hidden, false);
  assert.strictEqual(h.fields["local-time"].textContent, "00:03:05");
  assert.strictEqual(h.fields["utc-time"].textContent, "20:03:05");
  assert.strictEqual(h.fields.flag.attrs.src, "assets/flags/ae.svg");
  assert.strictEqual(h.fields["local-time"].attrs.datetime, at.toISOString());
  h.api.update({ market: MARKETS.markets[1], lang: "vi" }, at);
  assert.strictEqual(h.fields.market.textContent, "Việt Nam · HCM");
  assert.strictEqual(h.fields["local-time"].textContent, "03:03:05");
  assert.strictEqual(h.fields.flag.attrs.src, "assets/flags/vn.svg");
  assert.strictEqual(h.intervals.length, 1, "đổi thị trường không được tạo thêm timer");
  assert.strictEqual(h.intervals[0].delay, 1000);
  h.api.destroy();
  assert.strictEqual(h.intervals[0].cleared, true);
});

test("renderMarketBar(): truyền đúng thị trường và ngôn ngữ đang chọn cho clock", () => {
  const s = sbThiTruong("vn", "vi");
  let received = null;
  s.window.DailyNewsMarketClock = { update(ctx) { received = ctx; } };
  s.renderMarketBar(null);
  assert.ok(received, "renderMarketBar chưa gọi clock");
  assert.strictEqual(received.market.id, "vn");
  assert.strictEqual(received.lang, "vi");
});

test("Market Clock: markup, palette Light/Dark, tabular-nums và responsive", () => {
  assert.ok(/id="market-clock"/.test(html) && /data-clock="local-time"/.test(html) && /data-clock="utc-time"/.test(html));
  assert.ok(/aria-live="off"/.test(html), "clock không được đọc mỗi giây qua aria-live");
  assert.ok(/<script src="market-clock\.js"><\/script>/.test(html));
  assert.ok(/<link rel="stylesheet" href="market-clock\.css">/.test(html));
  const expected = { "mc-bg": "#F8FAFC", "mc-card": "#FFFFFF", "mc-border": "#E2E8F0", "mc-focus": "#E0F2FE", "mc-navy": "#0F172A", "mc-brand": "#1D4ED8" };
  Object.keys(expected).forEach((name) => assert.strictEqual(token(name), expected[name], name + " sai palette Light"));
  const dark = /:root\[data-theme="dark"\]\s*\{([\s\S]*?)\n\}/.exec(tokens);
  assert.ok(dark && /--mc-secondary:\s*#94A3B8/.test(dark[1]), "thiếu UTC secondary Dark");
  assert.ok(/font-variant-numeric:\s*tabular-nums/.test(marketClockCss));
  assert.ok(/\.market-clock__pulse/.test(marketClockCss) && /prefers-reduced-motion:\s*reduce/.test(marketClockCss));
  assert.ok(/@media \(max-width: 767px\)/.test(marketClockCss) && /@media \(max-width: 430px\)/.test(marketClockCss));
  assert.ok(/border-left:\s*1px solid var\(--mc-border\)/.test(marketClockCss));
});

(async () => {
  for (const t2 of asyncTests) {
    await t2.fn();
    console.log("  ✓ " + t2.ten);
  }
  console.log(so_test + " kiểm thử giao diện " + (process.exitCode ? "THẤT BẠI" : "hoàn tất"));
})();
