# 📰 Daily News — UAE · Vietnam Market Intelligence / Báo cáo tin tức thị trường UAE · Việt Nam

**English** · [Tiếng Việt](#tiếng-việt)

---

# English

**Daily News** is an automated system that collects, AI-summarises and publishes finance, economy and
investment news in **English / Vietnamese**, with **three PDF editions** (Vietnamese, English,
bilingual) and a website to browse the full archive.

* **Audience:** investors and analysts. The pipeline focuses on finance, economy and investment news and
  filters out entertainment and other non-essential stories.
* **Market priority:** UAE first, Vietnam second, international third.
* **Schedule:** twice a day, Vietnam time. cron-job.org can call `workflow_dispatch` at **08:00** and **17:00**;
  the repo also has a GitHub `schedule:` fallback at **07:50** and **16:20**. The preflight job skips an edition
  already present in the archive. *Run workflow* accepts `date` (`YYYY-MM-DD`) and `edition` (`auto`, `sang`,
  `chieu`); choosing them explicitly reruns that exact edition, while `auto` selects the latest due slot.
  Historical reruns use the 08:00/17:00 content cutoff and do not overwrite the other edition; future targets
  are rejected rather than published with a fabricated date.
* **Flow:** fetch news → de-duplicate and filter → AI summary → store → export 3 PDFs → update the website.
  Email and Google Drive are optional.
* **Website default language is English** (readers can switch to Vietnamese; the choice is remembered).
  The UAE section is always shown first.

---

## 1. Architecture and data flow

```
Sources                       Processing                      Archive (single source)        Publishing
──────────────────────────────────────────────────────────────────────────────────────────────────────────
Google News RSS (VN)   ┐                                   ┌─→ docs/data/YYYY-MM-DD.json ─→ website (index.html)
Google News RSS (EN)   │  collect → de-duplicate →         │   (sections / items,           │   + history search
CafeF, CafeBiz         ├→ filter → merge → Gemini summary  │    title, summary,             │
MediaStack (EN)        │  (UAE feeds are de-duplicated and │    title_en, summary_en)       └─→ Vietnamese PDF
Fed, ECB (RSS)         │   filtered BEFORE any AI call)    │        │                           English PDF
Gulf News API    (UAE) │                                   │        │                           Bilingual PDF
Khaleej Times API (UAE)┘                  docs/data/index.json ┘    │                         docs/pdf/YYYY-MM-DD-<session>[-en|-bi].pdf
                                                                     ↓
                                                   pdf_report.py reads the ARCHIVE → builds 3 PDFs
```

Core design point: **PDFs are built from the same archive the website displays**
(`docs/data/YYYY-MM-DD.json`), not from separate CSV tables. Therefore:

* The Vietnamese and English editions always match (same archive, same moment).
* The English edition prints `title_en` / `summary_en` created by `translate_en.py` — it is **never
  re-translated from the Vietnamese PDF**.
* A story with no translation is left out of the English edition only (and counted transparently in the
  metadata); Vietnamese text is never printed into an English report.

### Modules

| File | Role |
|---|---|
| `main.py` | Collects news (Google News, CafeF, CafeBiz, MediaStack, Fed/ECB, UAE feeds), calls Gemini, orchestrates publishing |
| `archive.py` | Archive: merges stories by day/session, `index.json`, saves PDFs per language (`docs/pdf/`) |
| `uae_sources.py` | **UAE adapters** (Gulf News, Khaleej Times): defensive JSON parsing, metadata-only storage, per-source status |
| `dedup.py` | **De-duplication**: within a run, against the last 14 days of the archive, and by age (see §5b) |
| `signal_filter.py` + `config/editorial_filter.yaml` | **Investor-signal filter**: lanes A/B/C, keep / review / drop, modes `off` / `shadow` / `enforce` |
| `source_registry.py` + `config/news_sources.yaml` | **Source Registry**: every source with status ACTIVE / DISABLED / NOT_CONFIGURED |
| `schema_migration.py` | Additive schema fields (`id`, `canonical_url`, `market`, `published_at`…) — never changes legacy fields |
| `translate_en.py` | Adds missing `title_en` / `summary_en` to the archive (only the missing part, with limits and loop protection) |
| `tom_tat_lai.py` | Re-summarises stories that failed at the API in an earlier run (bounded retries) |
| **`pdf_report.py`** | **Single source of PDF generation**: multilingual data model + 3 modes `vi` / `en` / `bilingual` |
| `dich_bu.py` | Script + manual workflow to back-fill translations for many old stories |
| `tools/backfill_pdfs.py` | Back-fills English / bilingual PDFs for days already in the archive |
| `tools/kiem_tra_nguon.py` | Live check of the UAE endpoints (run it on a machine with internet; read-only) |
| `docs/index.html` | Website: reads `data/index.json` + `data/YYYY-MM-DD.json`, language switch, 3 PDF downloads |
| `docs/design-tokens.css` | All design tokens (colour, type, spacing, radius, shadow) of the website |
| `docs/config/markets.json` | **Market registry**: per market its sections, flag, accent colour, background image(s), scrim, credit |
| `docs/assets/flags/`, `docs/assets/backgrounds/` | Flag SVGs (included) and background photos (uploaded by you) |
| `tests/` | Tests for PDF, archive, pipeline, UAE sources, de-duplication, filter, UI (no network / AI calls) |

---

## 2. Three PDF editions

| Edition | Content | File name when generated | Stored in archive |
|---|---|---|---|
| Vietnamese | **BÁO CÁO PHÂN TÍCH TIN TỨC THỊ TRƯỜNG** (with Executive Summary) | `Daily_News_Vietnamese_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<sang\|chieu>.pdf` |
| English | **DAILY GLOBAL NEWS BRIEFING** | `Daily_News_English_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<session>-en.pdf` |
| Bilingual | Vietnamese part + English part in **one** file | `Daily_News_Bilingual_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<session>-bi.pdf` |

(`sang` = morning session, `chieu` = afternoon session; the split is at 12:00 Vietnam time.)

File names include hour–minute–second, so a report is **never overwritten**. The Vietnamese PDF path keeps
the legacy convention (`YYYY-MM-DD-sang.pdf`) so every published link keeps working.

### PDF layout (identical in all three editions)

1. **Cover:** *DN · DAILY NEWS* brand block, report title, subtitle, session + data date, generation time
   (GMT+7), three figures (total stories · sections · edition), **table of contents** and a data-source line.
2. **Executive Summary**, in **two separate blocks:** *Domestic summary* (PART I · VIETNAM) and *World
   summary* (PART II · INTERNATIONAL). Each block has its story count, section count and 4 **notable
   headlines** (click to open the original). The opening sentence and all figures come from counted data.
   The summary is **for investors only**: macro / economy / corporate stories are pushed up; social, crime,
   entertainment, sport and weather stories are excluded from the summary (the excluded count is shown
   under the opening sentence). The detail tables keep **every story** but also rank economic stories first
   in each section. The rules are keyword-only, deterministic, with no AI call — see `tin_phu_hop()` and
   `diem_uu_tien()` in `pdf_report.py`; the website uses an equivalent rule set (`rankItem()`).
3. **Parts and sections.** The *UAE top stories* section (Gulf News, Khaleej Times) currently sits in Part II
   (international). Moving it to its own Part I is planned.
4. **Report information:** data date, session, language, generation time, number of stories, number dropped,
   time zone, sources.

Each story shows: publish time (Vietnam time), category label, **headline with the link to the original
embedded**, source name, AI summary. There is no separate link list: every URL lives inside the headline.

Vietnamese and English use the **same layout**; the bilingual file is the Vietnamese part followed by the
English part. Untranslated stories do **not** appear in the English edition; the number left out is
recorded on the cover and the information page.

### Technical requirements met

* Unicode and Vietnamese diacritics (Times New Roman / DejaVu fonts) — verified by extracting text from the PDF.
* Tables do not overflow; long titles wrap; rows are not split across pages.
* Original links are clickable (`/URI` annotation), embedded in the headline.
* Page numbers + header/footer on every page except the cover.
* All dates/times in `Asia/Ho_Chi_Minh` (GMT+7).
* Large reports (tested with 300 long stories) still export.

### Two PDF engines

`pdf_report.py` prefers **WeasyPrint** (HTML/CSS → PDF, used on GitHub Actions). If WeasyPrint cannot start
(missing `libpango`), the system **automatically switches to ReportLab** (pure Python) and still exports all
three PDFs with equivalent layout. The switch is logged.

---

## 3. Website and PDF downloads

* Reads `docs/data/index.json` (days, sessions, PDF list per language) and `docs/data/YYYY-MM-DD.json`.
* Each day has a **Download PDF reports** action bar with three short links **VI · EN · VI+EN**, with
  states: preparing, double-click guard, error with *Retry*, and *Not available* when that edition is missing.
  Paths come from `index.json → reports[session][language]`, falling back to the legacy `pdfs` key.
* **Language: English is the default.** The VI ⇄ EN switch changes the page title, filter labels, story
  headlines and summaries, section labels, session labels, empty/error messages and the download buttons.
  Proper names, tickers and indices (VN-Index, HOSE…) are not translated. The language is written
  explicitly in links (`&l=en` / `&l=vi`) so shared links never change meaning, and a reader who chose
  Vietnamese is remembered (`localStorage`).
* **Markets (UAE / Vietnam / …):** a **market bar** under the header has one button per market with its flag
  and story count. The page shows only that market's sections, followed by the shared global-macro sections
  (switch off per market with `show_global: false`). The choice is written in the link (`&m=uae` / `&m=vn`),
  remembered in `localStorage`, and old links (`?r=dom|intl`) still work. The first visit opens `default` from
  the config (UAE). Search still covers all markets. Markets are defined in `docs/config/markets.json`, so
  adding one needs no code change — see [`HUONG_DAN_THI_TRUONG.md`](HUONG_DAN_THI_TRUONG.md) (Vietnamese).
* **Market background:** each market has a full-screen photo **behind** the page (`z-index: -1`, no pointer
  events) under a scrim in the page's own background colour, denser behind the reading column so text stays
  legible in light and dark mode. Two layers cross-fade on switch; phones get a lighter `image_mobile`; Data
  Saver skips the photo. If an image is missing the page shows a fallback colour — it never breaks. Photos
  are uploaded by you to `docs/assets/backgrounds/`; check each photo's licence and use `credit` for attribution.

### Bilingual mode (`v=bi`)

Each story is **two cards** (VI left, EN right) of equal height; inside each card, rows are anchored
line by line: **label → headline → summary → footer** (`--bi-head-lines`, estimated by `biHtml()`,
1–4 lines). The footer keeps time, session and actions aligned at the bottom. Below 768 px the two cards stack vertically.

### Light / Dark / System

Three header buttons let readers choose **Light**, **Dark**, or **System** directly in one click—no cycling
through intermediate modes. `docs/theme.js` applies the choice before the stylesheet loads, persists it in
`localStorage.theme`, and follows `prefers-color-scheme` while System is selected. All website components use
the light/dark tokens in `docs/design-tokens.css`; PDF reports remain light for printing and archiving.

### Staleness warning

The page compares the newest day in `data/index.json` with the reader's clock. If the newest edition is
older than **30 hours** (the twice-daily run normally never exceeds 12 hours), a small banner explains which
edition is the latest, so readers know there is *no newer edition* rather than assuming the page is broken.
The banner is hidden in print and makes no external network call.

### Design (Dec 2026 — *Quiet Intelligence / Editorial Briefing*)

Direction: **content leads, tools step back** — a financial newspaper surface, not an admin dashboard.

* **Two top bars.** Global bar (60 px, white): identity + language switch only. Context bar: search box,
  *Search* and *Filter* buttons, day switcher ← `07/12/2026` →.
* **Advanced filters in a popover** (source, session, date range, accent sensitivity): opens with *Filter*,
  closes with `Esc`, outside click or *Apply*.
* **Sidebar = editorial timeline:** 14 px day, muted weekday, light story count; two tiny session labels
  per day (`S`/`C` in Vietnamese, `M`/`A` in English). A label is **on** only when that session really has
  stories (`ed_counts` in `index.json`) and **dim with a dashed border** otherwise — no guessed data.
* **Day hero:** the date is the headline (serif, 26–32 px); *All day / Morning / Afternoon* is a text
  segmented summary with tabular numbers (counts follow the selected market).
* **Story item:** GitHub-style panel for every market (UAE and Vietnam): `category · source` label →
  **serif headline 19 px / 700 / 1.4 for every story** → 14 px muted summary → a subtle footer divider with
  time, session and actions. White card, 1 px border, 8 px radius, 20 px padding.
* **Section header:** 25 px / 700, uppercase eyebrow, 2 px rule, count label on the right. The UAE section's
  eyebrow reads `UAE`.
* **Design tokens:** every colour / size / spacing / radius / shadow lives in `docs/design-tokens.css`; no
  inline `style="..."` and no hard-coded hex colours in components.
* **Full states:** skeleton while loading, empty state, error + *Retry*, 2 px focus ring, hover states.
* **Responsive:** ≥ 1280 px sticky 272 px sidebar + reading column ≤ 780 px; 1024–1279 px sidebar 220 px;
  ≤ 1023 px sidebar becomes a horizontal day strip; ≤ 767 px single column, filter as full-width drawer.
* No decorative gradients, no glassmorphism; 150–200 ms transitions only.
* **Dark mode** via `prefers-color-scheme`, respects `prefers-reduced-motion`, text contrast ≥ 4.5:1.
* No external resources (no web fonts, no CDN): the page works offline.

### Hosting

The website is the static folder **`docs/`** (`index.html`, `data/`, `pdf/`).

* **GitHub Pages:** *Settings → Pages → Source: GitHub Actions*. The workflows that deploy Pages fail with
  `Get Pages site failed … Not Found` if Pages is not enabled.
* **Vercel:** import the repository and set **Root Directory = `docs`**, Framework Preset *Other*, no build
  command. Do **not** choose the repository root (Vercel detects Python and tries to build an app). Data
  updates are committed by GitHub Actions and Vercel redeploys on each commit. Check Vercel's current terms
  for your plan (the Hobby plan is for personal, non-commercial use) and whether the page must be private.

---

## 4. Run locally

```bash
# 1) Install
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt          # or requirements-dev.txt if you want to run tests

# Linux: WeasyPrint needs system libraries (if missing, ReportLab is used automatically)
sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 fonts-symbola

# 2) Environment variables (no key is stored in the source code)
export GEMINI_API_KEY="..."              # required for AI summaries
export MEDIA_STACK_API_KEY="..."         # optional (Mediastack source)

# 3) Fetch + summarise, WITHOUT exporting PDFs / archive / email
python main.py --build

# 4) Export PDFs + save to archive + (email if ENABLE_EMAIL=true)
python main.py --publish

# Or run everything once: python main.py
```

Other useful modes:

```bash
# Re-export the 3 PDF languages for one day from the archive — no fetching, no AI calls
python main.py --only-pdf --date 2026-12-07 --lang vi,en,bilingual

# Back-fill English / bilingual PDFs for the whole history
python tools/backfill_pdfs.py                      # skips files that already exist
python tools/backfill_pdfs.py --from 2026-12-01 --force

# Build one report directly with the pdf_report CLI
python pdf_report.py --date 2026-12-07 --lang en --out /tmp/report_en.pdf

# Preview the website at http://localhost:8080
python -m http.server 8080 --directory docs

# Check the two UAE endpoints live (read-only; needs internet)
python -m tools.kiem_tra_nguon --mo-link
```

Notes: `NGAY_XUAT_BAN=YYYY-MM-DD` and `PHIEN=sang|chieu` pin the date/edition for a run or test;
`python main.py --build --date YYYY-MM-DD --edition sang|chieu` and the matching `--publish` command use the
same target. If `--edition` is omitted, the selector chooses the latest due edition. Email is sent only when
the Actions variable `ENABLE_EMAIL=true` (off by default — tests never send real mail).

---

## 5. Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests/          # 246 tests: PDF, archive, pipeline, UAE sources, de-duplication, filter, workflows…
node tests/frontend_test.js         # 97 UI tests (Node.js >= 18)
python -m tools.soat_du_lieu        # audit the real archive; --nghiem-khac = errors only, exit code 1
python -m tools.kiem_tra_kho        # archive must stay lean (PDF count, size, daily JSON size)
```

(Counts measured on 20/12/2026 with a populated archive; in a brand-new repo without `docs/data` two data-
dependent tests are skipped.) These layers run automatically on **every pull request** through `ci.yml`.
The daily workflow also runs the Python tests **before** fetching news, so a broken file stops the run early.

### Archive quality audit (`tools/soat_du_lieu.py`)

Reads all `docs/data/*.json` and reports **errors** (block merge) and **warnings**:

| Level | Code | Meaning |
|---|---|---|
| Error | `thieu_tieu_de`, `thieu_tom_tat` | Vietnamese story missing content |
| Error | `thieu_title_en`, `thieu_summary_en` | missing English translation |
| Error | `loi_api`, `loi_api_en` | leftover API-error placeholder text |
| Error | `chua_dich` | English text still Vietnamese (≥ 6 diacritics, or ≥ 15% accented characters) |
| Error | `index_thieu`, `index_thua`, `ngay_rong` | `index.json` out of sync with the day files, or an empty day file |
| Warning | `trung_tieu_de` | the same story appears in both morning and afternoon sessions |

### Test files

* `tests/test_pdf_report.py` — multilingual model, vi/en separation, no API-error text, HTML escaping, valid
  PDFs, Vietnamese diacritics, clickable links, 300-story report, unique file names, real repo data
  (skipped when the repo has no `docs/data` yet).
* `tests/test_archive.py` — session merging without loss, link de-duplication, 3 PDFs per language, `index.json`.
* `tests/test_pipeline.py` — `dang_ban_tin()` with AI/network/Drive/email mocked: all 3 PDFs and
  `index.json`; one failing language never loses another; no hard-coded keys.
* `tests/test_uae_sources.py`, `tests/test_dedup.py`, `tests/test_uae_pipeline.py` — UAE adapters,
  de-duplication, source-section exclusion, end-to-end offline run. **All API data in these tests is mock
  data**; the Gulf News fixture is built from the structure seen in a screenshot plus common field names, so
  it does not prove the live API returns exactly that (use `tools/kiem_tra_nguon.py` for that).
* `tests/test_signal_filter.py`, `tests/test_schema_migration.py`, `tests/test_source_registry.py` — filter,
  additive schema, source registry.
* `tests/test_workflows.py` — workflow structure (tests before fetching, `workflow_dispatch` plus the two-slot
  `schedule` fallback and target selection). It reads `.github/workflows/daily_news.yml`, so that file and the
  test must be updated together.
* `tests/frontend_test.js` — UI: three-language download block, `pdfCho()`, labels per language, default
  English, market switching (view filter, counts, links, background layers), `ed_counts`, S/C ↔ M/A labels, tokens.
* `tests/test_markets.py` — validates `docs/config/markets.json`: unique ids, real sections, flag SVGs, safe background settings, image weight once uploaded.

The tests do **not** call Gemini, the network or email, and consume no API credit.

### How is a missing English summary shown?
International stories (AP, BBC, Politico…) already have English headlines; these are written straight into
`title_en` (`translate_en.py`, or `python tools/backfill_title_en.py` for the old archive — verbatim copy, no
AI). If a story has **no `summary_en`**, the English page shows *“The English summary for this story is not
ready yet…”* with a *Not translated* label — it **never** shows the Vietnamese summary instead. The workflow
**Dich bu tieng Anh cho tin cu** (`dich_bu_tieng_anh.yml`) back-fills translations.

**Why were stories missed?** Translation runs in batches of 25 per Gemini call. A failed batch is skipped; two
consecutive failures stop the step. Fixes: (1) "translated" counts only if the translation has text and is
not Vietnamese; (2) days still missing translations are written to `docs/data/_cho_dich.json` and processed
first next time (oldest first); (3) `_cho_dich.json` does not match `YYYY-MM-DD.json`, so the site does not
treat it as a day.

### Archive maintenance (`tools/don_kho.py`)

```bash
python -m tools.don_kho --xem-truoc                       # dry run
python -m tools.don_kho --khu-trung-tin --ca-muc          # merge duplicate stories
python -m tools.don_kho --don-pdf --giu-ngay 60           # keep the last 60 days of PDFs
```

* **Merge duplicates:** same title (accents and ` - VnExpress`-style suffix removed) or same normalised link,
  **and** non-contradictory summaries. The earlier session's copy is kept; gaps (time, translation) are filled
  from the duplicate. Same title with very different summaries keeps both.
* **PDF clean-up:** files older than 60 days are removed from Git and logged in `docs/data/_pdf_luu_tru.json`.
  Daily data in `docs/data` is **never** deleted.
* `tools/kiem_tra_kho.py` blocks CI above 700 PDF files / 120 MB / 400 KB per day.

### Cold PDF storage — old PDFs stay downloadable (`tools/kho_lanh.py`)

Before removal, PDFs are uploaded to **GitHub Releases** by month (`pdf-YYYY-MM`):

```bash
python -m tools.khoi_phuc_pdf              # recover cleaned-up PDFs FROM GIT HISTORY (original, not rebuilt)
python -m tools.kho_lanh --luu-tru         # package by month + upload Release + update ledger
python -m tools.kho_lanh --kiem-tra-link   # verify every URL in the ledger has a real asset
python -m tools.kho_lanh --nap-lai         # download all archived PDFs back to docs/pdf
```

The ledger `docs/data/_pdf_luu_tru.json` records month, day, file name and URL. The website reads it and shows
an `Archive` button instead of “No PDF”. The order in `don_kho.yml` is **archive first, delete after**.

---

## 5b. UAE sources (Gulf News, Khaleej Times, WAM, Emirates247), filtering and de-duplication

* Declared in `config/news_sources.yaml` (`uae_gulf_news`, `uae_khaleej_times`, `uae_wam_latest`,
  `uae_wam_emirates`, `uae_emirates247_trending`, `uae_emirates247_featured`); adapters in `uae_sources.py`; de-duplication in `dedup.py`.
* **WAM (Emirates News Agency)** uses two public JSON endpoints (`…GetViewByUrl?url=en/list/latest-news` and
  `…?url=en/category/emirates-news`). Their structure is known only from screenshots, the article link is
  *inferred* from `urlSlug`, and WAM's terms of use are **not yet checked** (UNVERIFIED). Emergency off:
  `NEWS_SOURCES_DISABLED=uae_wam_latest,uae_wam_emirates`.
* **Emirates247** uses `…/api/trending` and `…/api/featured-articles`. Neither feed carries a description, so the AI
  summary is based on the headline only (1–2 sentences). `pubDate` of the trending feed has no time zone and is
  **assumed** to be UAE time (UTC+4); the featured-feed link is built from `permalinkPath` (inferred). Terms of use
  not yet checked (UNVERIFIED). Emergency off: `NEWS_SOURCES_DISABLED=uae_emirates247_trending,uae_emirates247_featured`.
* **Summary prompt** for UAE stories lives in `config/prompts/uae_summary.md` (2–3 sentences, no invented facts;
  1–2 sentences when the source gives only a headline). Edit the file, no code change needed.
* **Metadata only:** headline, short description (≤ 300 characters), author, publish time, outlet name and a
  link back to the original article. Full text is never stored or shown.
* **Three-layer de-duplication:** within one run (same id / same URL after tracking parameters are removed /
  near-identical headline), against the last 14 days in the archive, and by age (stories older than 48 h are
  dropped). The same story from two outlets keeps one article and lists the other in `related_articles`;
  related stories keep both. Dropped stories, with reasons, are in `docs/data/_loai/<date>.json`.
* **Investor-signal filter** runs before any Gemini call (`filter_policy: keep_only`; tune
  `config/editorial_filter.yaml`). A **source-section filter** (`exclude_sections` in the YAML) drops stories
  the outlet itself labels as sport, entertainment, lifestyle etc. before any keyword check.
* **Per-source status** (`docs/data/_nguon_trang_thai.json`): a source that returns data the parser cannot read
  is recorded as a structure error — never silent, never invented news. Unconfigured sources stay DISABLED.
* **Kill switch** without touching code: set `NEWS_SOURCES_DISABLED=uae_gulf_news,uae_khaleej_times` (or
  `enabled: false` in the YAML).
* **Honest limits:** these are the websites' own internal JSON endpoints, **not documented public APIs**; the
  Gulf News structure is **unverified** (parsed defensively); the Khaleej Times article link is built from the
  `slug` (the sample response has no `url`). Gulf News' terms of use restrict copying/republishing and state
  *non-commercial use only*, with other uses requiring the owner's written permission — read each source's
  `note` and seek permission before commercial use. Khaleej Times' terms were not found; `robots.txt` of
  neither site has been checked. Run `python -m tools.kiem_tra_nguon --mo-link` to see HTTP status, field
  coverage and `robots.txt` rules.

### Editorial filter modes

`mode` in `config/editorial_filter.yaml`: `off` (do nothing) · `shadow` (default: only labels each story with
`lane`, `loc`, `loc_ly_do`) · `enforce` (drops `drop` stories and logs them to `docs/data/_loai/`). Stories
marked `review` are never dropped by this tier. UAE sources apply their own `keep_only` policy.

---

## 6. Automation (GitHub Actions)

| Workflow | Trigger | What it does |
|---|---|---|
| `daily_news.yml` | `workflow_dispatch` + `schedule` fallback (07:50/16:20 Vietnam time); cron-job.org can dispatch at 08:00/17:00 | Preflight selects date/edition and skips duplicates → install → **run tests** → `--build` → `--publish` (3 PDFs, archive, email if on) → commit the same target → deploy Pages. |
| `dich_bu_tieng_anh.yml` | Manual | Back-fill translations for many old stories → commit `docs/data` → deploy Pages |
| `xuat_bu_pdf.yml` | Manual | Back-fill English / bilingual PDFs for a date range |
| `ci.yml` | Every pull request + push to `main` | UI tests + Python tests + archive audit + "lean archive" check. **No** AI calls, no secrets. |
| `don_kho.yml` | Schedule (Monday 03:00 UTC) + manual | Archive old PDFs to Release **first**, then clean Git; merge duplicate stories |
| `kho_lanh.yml` | Manual | Put old PDFs on GitHub Releases by month, write the ledger, verify links |
| `canh_bao_that_bai.yml` | When any workflow above finishes | Opens an Issue (`canh-bao-tu-dong`) with log + fix when a workflow fails; **closes it** when it succeeds again |

### Setting up cron-job.org (primary trigger)

Create a job with **POST** to
`https://api.github.com/repos/<OWNER>/<REPO>/actions/workflows/daily_news.yml/dispatches`, body
`{"ref":"main"}`, headers `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
`X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`; schedule hours **8** and **17**, minute
**0**, in Vietnam time. The token is a fine-grained personal access token limited to this repository with
*Actions: Read and write*. HTTP **204** means GitHub accepted the request, not that the run succeeded.
Never commit the token. cron-job.org remains the primary trigger, but the in-repo `schedule:` is now a backup;
if its job is paused, deleted or its token expires, check both cron-job.org (expect HTTP 204) and the Actions
schedule runs when a day is missing. The preflight skips an edition already in the archive to avoid duplicate runs.

Fault-tolerance rule: a failing news source, a failing Gemini call, a failing PDF language, Drive or email
**is only logged** — PDFs already built and data already saved stay intact (only a failure to write the data
archive turns the job red, because every later step depends on it).

---

## 7. Configuration (environment variables / GitHub Secrets)

| Name | Required | Used for |
|---|---|---|
| `GEMINI_API_KEY` | ✅ | AI summaries + English translation (key from Google AI Studio; free tier has rate limits) |
| `MEDIA_STACK_API_KEY` | ⬜ | Mediastack source (skipped if missing) |
| `NEWS_SOURCES_DISABLED` | ⬜ | Comma-separated `source_id` list to switch off at runtime |
| `ENABLE_EMAIL` (Actions variable) | ⬜ | `"true"` to send email (off by default) |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `RECIPIENT_EMAILS` | ⬜ | Send email (Bcc) with PDFs |
| `GDRIVE_SERVICE_ACCOUNT_JSON`, `GDRIVE_FOLDER_ID` | ⬜ | Upload PDFs to Google Drive |
| `PHIEN` | ⬜ | Force session `sang` / `chieu` for test runs |
| `NGAY_XUAT_BAN` | ⬜ | Pin the archive date `YYYY-MM-DD`; normally set by the workflow preflight |

No key or password is in the source code; sensitive values are read from the environment and never printed.
The Gulf News and Khaleej Times endpoints need no API key. Note: content sent to Gemini on a free tier may be
used by Google to improve its products — send only public news, not client data.

---

## 8. Troubleshooting

| Symptom | Common cause | Fix |
|---|---|---|
| Workflow: `Could not open requirements-dev.txt` | The file is missing from the repo | Copy `requirements-dev.txt` from the source package into the repo root |
| Test fails in `test_workflows.py` about `schedule` or `workflow_dispatch` | `tests/test_workflows.py` and `.github/workflows/daily_news.yml` are out of sync | Update both together; the workflow must keep dispatch inputs and the two scheduled fallback slots |
| A day has no news | cron-job.org did not fire, GitHub rejected the call, or the scheduled run is disabled | Check cron-job.org history and both scheduled/manual runs in Actions; rerun with *Run workflow* and explicitly select `date` + `edition` when needed |
| `deploy-site` fails: `Get Pages site failed … Not Found` | GitHub Pages not enabled | *Settings → Pages → Source: GitHub Actions*, then re-run the failed job |
| Test fails: `No such file … docs/data` in a brand-new repo | No archive yet | Use the current `tests/test_pdf_report.py` and `tools/kiem_tra_kho.py` (they skip / isolate correctly) |
| UAE section empty or a source shows an error | Endpoint changed, blocked, or every story was filtered | Read the `[UAE]` log lines in *Step 1*; run `python -m tools.kiem_tra_nguon --mo-link`; see `docs/data/_loai/<date>.json` for why stories were dropped |
| A sports / lifestyle story slipped into UAE news | Category not in `exclude_sections` | Add the outlet's section name to `exclude_sections` in `config/news_sources.yaml` |
| English edition missing stories | Not translated yet (`translate_en.py` has not reached them, or Gemini quota) | Check the "skipped" count on the PDF cover; run "Dich bu tieng Anh" or `python dich_bu.py`, then `python main.py --only-pdf --date YYYY-MM-DD --lang en` |
| Log says "WeasyPrint unavailable" | `libpango` missing | Harmless: ReportLab is used. To use WeasyPrint install `libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0` |
| Download button says "Not available for this day" | No PDF of that language for that day | `python tools/backfill_pdfs.py --from <date>` (no AI calls) |
| Empty PDF | No stories that day, or all untranslated (`en`) | Check `docs/data/<date>.json`; see the dropped count in the log |
| Website does not show the new day | `index.json` not updated | `python archive.py --rebuild-index` |
| Gemini keeps returning 429 | Quota exhausted | A wait budget + retry exist; failed stories are saved and re-summarised next run |
| cron-job.org returns 401 / 403 / 404 / 422 | Wrong or expired token / missing *Actions* permission / wrong owner-repo-file / wrong branch name | Recreate the token with *Actions: Read and write*; check the URL and the `ref` in the body |

---

## 9. System requirements

* Python 3.9+ (3.11 recommended; the UAE modules use `zoneinfo`), Node.js ≥ 18 (UI tests only).
* A Gemini API key ([Google AI Studio](https://aistudio.google.com/api-keys)); Mediastack is optional.
* Gmail SMTP (App Password) if email is used.

Step-by-step installation (create the repo, App Password, Service Account, Secrets): see
[`HUONG_DAN_CAI_DAT.md`](HUONG_DAN_CAI_DAT.md) (Vietnamese).

---
---

# Tiếng Việt

[English](#english) · **Tiếng Việt**

**Daily News** là hệ thống tự động thu thập, tóm tắt bằng AI và xuất bản tin tức tài chính – kinh tế – đầu tư
hai ngôn ngữ **Việt / Anh**, kèm **ba phiên bản PDF** (tiếng Việt, tiếng Anh, song ngữ) và trang web tra cứu
toàn bộ lịch sử bản tin.

* **Đối tượng:** nhà đầu tư và chuyên gia phân tích. Hệ thống tập trung vào tin tài chính, kinh tế, đầu tư và
  lọc bớt tin giải trí, tin không cần thiết.
* **Thứ tự ưu tiên thị trường:** UAE trước, Việt Nam sau, quốc tế thứ ba.
* **Lịch chạy:** 2 lần mỗi ngày (giờ Việt Nam). cron-job.org có thể gọi `workflow_dispatch` lúc **8h00** và
  **17h00**; repo cũng có lịch `schedule:` dự phòng lúc **07:50** và **16:20**. Bước preflight bỏ qua phiên đã
  có trong kho. *Run workflow* nhận `date` (`YYYY-MM-DD`) và `edition` (`auto`, `sang`, `chieu`); chọn rõ để chạy
  lại đúng phiên, còn `auto` chọn slot đã đến lịch gần nhất. Chạy bù lịch sử dùng cutoff 08:00/17:00 và không
  ghi đè phiên kia; target ở tương lai bị từ chối thay vì tạo ngày giả.
* **Luồng:** lấy tin → khử trùng + lọc → tóm tắt AI → lưu kho → xuất 3 PDF → cập nhật trang web. Email và Google
  Drive là tùy chọn.
* **Trang web mặc định tiếng Anh** (người đọc đổi sang tiếng Việt được, lựa chọn được nhớ). Mục UAE luôn đứng đầu.

---

## 1. Kiến trúc & luồng dữ liệu

```
Nguồn tin                  Xử lý                             Kho (nguồn duy nhất)           Xuất bản
──────────────────────────────────────────────────────────────────────────────────────────────────────────
Google News RSS (VN)   ┐                                   ┌─→ docs/data/YYYY-MM-DD.json ─→ trang web (index.html)
Google News RSS (EN)   │  thu thập → khử trùng → lọc →     │   (sections / items,           │   + tìm kiếm lịch sử
CafeF, CafeBiz         ├→ gộp → tóm tắt Gemini (tiếng Việt)│    title, summary,             │
MediaStack (EN)        │  (tin UAE được khử trùng và lọc   │    title_en, summary_en)       └─→ PDF tiếng Việt
Fed, ECB (RSS)         │   TRƯỚC khi gọi AI)               │        │                           PDF tiếng Anh
Gulf News API    (UAE) │                                   │        │                           PDF song ngữ
Khaleej Times API (UAE)┘                  docs/data/index.json ┘    │                         docs/pdf/YYYY-MM-DD-<phiên>[-en|-bi].pdf
                                                                     ↓
                                                   pdf_report.py đọc KHO → dựng 3 PDF
```

Điểm cốt lõi: **PDF được dựng từ chính kho dữ liệu mà trang web đang hiển thị**
(`docs/data/YYYY-MM-DD.json`), không phải từ các bảng CSV rời rạc. Nhờ vậy:

* Bản tiếng Việt và bản tiếng Anh luôn khớp nội dung (cùng một kho, cùng một thời điểm).
* Bản tiếng Anh in `title_en` / `summary_en` do `translate_en.py` tạo ra — **không dịch lại từ PDF tiếng Việt**.
* Tin thiếu bản dịch chỉ bị bỏ khỏi bản tiếng Anh (và được đếm minh bạch trong metadata), không bao giờ in
  tiếng Việt vào báo cáo tiếng Anh.

### Các module

| Tệp | Vai trò |
|---|---|
| `main.py` | Thu thập tin (Google News, CafeF, CafeBiz, MediaStack, Fed/ECB, nguồn UAE), gọi Gemini tóm tắt, điều phối xuất bản |
| `archive.py` | Kho lưu trữ: gộp tin theo ngày/phiên, `index.json`, lưu PDF theo ngôn ngữ (`docs/pdf/`) |
| `uae_sources.py` | **Bộ đọc nguồn UAE** (Gulf News, Khaleej Times): đọc JSON phòng thủ, chỉ lưu siêu dữ liệu, ghi trạng thái từng nguồn |
| `dedup.py` | **Chống trùng lặp**: trong một lần chạy, so với 14 ngày trong kho, và theo độ mới (xem §5b) |
| `signal_filter.py` + `config/editorial_filter.yaml` | **Bộ lọc tín hiệu đầu tư**: lane A/B/C, keep / review / drop, chế độ `off` / `shadow` / `enforce` |
| `source_registry.py` + `config/news_sources.yaml` | **Source Registry**: mọi nguồn có trạng thái ACTIVE / DISABLED / NOT_CONFIGURED |
| `schema_migration.py` | Trường dữ liệu cộng thêm (`id`, `canonical_url`, `market`, `published_at`…) — không đổi trường cũ |
| `translate_en.py` | Dịch bổ sung `title_en` / `summary_en` cho kho (chỉ dịch phần thiếu, có giới hạn & chống lặp) |
| `tom_tat_lai.py` | Tự tóm tắt lại các tin bị lỗi API ở lần chạy trước (có giới hạn số lần thử) |
| **`pdf_report.py`** | **Nguồn duy nhất dựng PDF**: mô hình dữ liệu đa ngữ + 3 chế độ `vi` / `en` / `bilingual` |
| `dich_bu.py` | Script + workflow chạy tay để dịch bù số lớn tin cũ |
| `tools/backfill_pdfs.py` | Xuất bù PDF tiếng Anh / song ngữ cho các ngày đã có trong kho |
| `tools/kiem_tra_nguon.py` | Kiểm tra trực tiếp hai endpoint UAE (chạy trên máy có mạng; chỉ đọc) |
| `docs/index.html` | Trang web: đọc `data/index.json` + `data/YYYY-MM-DD.json`, chuyển ngôn ngữ, tải 3 bản PDF |
| `docs/design-tokens.css` | Toàn bộ token thiết kế (màu, chữ, khoảng cách, bo góc, bóng đổ) của trang web |
| `docs/config/markets.json` | **Danh sách thị trường**: chuyên mục, cờ, màu nhấn, ảnh nền, độ phủ, ghi nguồn ảnh của từng thị trường |
| `docs/assets/flags/`, `docs/assets/backgrounds/` | Cờ SVG (đã kèm) và ảnh nền (bạn tự upload) |
| `tests/` | Kiểm thử PDF, kho, quy trình, nguồn UAE, chống trùng, bộ lọc, giao diện (không gọi mạng/AI) |

---

## 2. Ba phiên bản PDF

| Phiên bản | Nội dung | Tên file khi tạo | Lưu trong kho |
|---|---|---|---|
| Tiếng Việt | **BÁO CÁO PHÂN TÍCH TIN TỨC THỊ TRƯỜNG** (có Tóm tắt điều hành) | `Daily_News_Vietnamese_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<sang\|chieu>.pdf` |
| Tiếng Anh | **DAILY GLOBAL NEWS BRIEFING** | `Daily_News_English_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<phiên>-en.pdf` |
| Song ngữ | Phần tiếng Việt + phần tiếng Anh trong **một** file | `Daily_News_Bilingual_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<phiên>-bi.pdf` |

(`sang` = phiên sáng, `chieu` = phiên chiều; mốc chia là 12:00 giờ Việt Nam.)

Tên file có giờ–phút–giây nên **không bao giờ ghi đè báo cáo cũ**. Đường dẫn PDF tiếng Việt giữ đúng quy ước
cũ (`YYYY-MM-DD-sang.pdf`) để mọi link đã phát hành vẫn dùng được.

### Bố cục PDF (giống nhau ở cả ba phiên bản)

1. **Bìa**: khối thương hiệu *DN · DAILY NEWS*, tiêu đề, phụ đề, phiên + ngày dữ liệu, giờ tạo (GMT+7), ba ô
   số liệu (tổng số tin · số chuyên mục · phiên bản), **mục lục** và dòng nguồn dữ liệu.
2. **Tóm tắt điều hành / Executive Summary** — chia **hai khối riêng**: *Tóm tắt tin trong nước* (PHẦN I ·
   TRONG NƯỚC) và *Tóm tắt tin thế giới* (PHẦN II · QUỐC TẾ). Mỗi khối có số tin phù hợp, số chuyên mục và 4
   **tiêu đề đáng chú ý** (bấm mở bài gốc). Câu mở đầu và các con số đều lấy từ dữ liệu đếm được.
   Tóm tắt **chỉ dành cho nhà đầu tư**: tin vĩ mô – kinh tế – doanh nghiệp được đẩy lên trước; tin xã hội /
   hình sự / giải trí / thể thao / thời tiết bị loại khỏi phần tóm tắt (số tin bị loại ghi dưới câu mở đầu).
   Bảng chi tiết phía sau **giữ nguyên đủ tin** nhưng cũng xếp tin kinh tế lên đầu mỗi chuyên mục. Quy tắc lọc
   thuần từ khóa, tất định, không gọi AI — xem `tin_phu_hop()` và `diem_uu_tien()` trong `pdf_report.py`;
   trang web dùng bộ quy tắc tương đương (`rankItem()`).
3. **Các phần và chuyên mục.** Mục *Tin nổi bật UAE* (Gulf News, Khaleej Times) hiện nằm ở Phần II (quốc tế);
   việc đưa lên Phần I riêng nằm trong kế hoạch.
4. **Thông tin tạo báo cáo**: ngày dữ liệu, phiên, ngôn ngữ, giờ tạo, số tin, số tin bị bỏ, múi giờ, nguồn.

Mỗi tin gồm: giờ đăng (giờ VN), nhãn chuyên mục, **tiêu đề — đã gắn chìm link tới bài gốc**, nguồn báo, tóm
tắt AI. Không có trang "danh mục link" riêng: toàn bộ đường dẫn nằm ngay trong tiêu đề.

Nội dung tiếng Việt và tiếng Anh dùng **cùng một bố cục**; bản song ngữ là phần tiếng Việt nối tiếp phần tiếng
Anh. Tin chưa có bản dịch **không** xuất hiện trong bản tiếng Anh; số lượng bị bỏ được ghi ở bìa và trang thông tin.

### Yêu cầu kỹ thuật đã đáp ứng

* Unicode + dấu tiếng Việt (font Times New Roman/DejaVu) — đã kiểm thử bằng cách trích xuất text từ PDF.
* Bảng không tràn trang, tiêu đề/tóm tắt dài tự xuống dòng; dòng không bị cắt giữa hai trang.
* Link gốc bấm được (annotation `/URI`) và **gắn chìm trong tiêu đề**, không in URL thô.
* Số trang + header/footer trên mọi trang (trừ bìa).
* Mọi ngày giờ hiển thị theo `Asia/Ho_Chi_Minh` (GMT+7).
* Báo cáo lớn (kiểm thử với 300 tin dài) vẫn xuất được.

### Hai bộ dựng PDF

`pdf_report.py` ưu tiên **WeasyPrint** (HTML/CSS → PDF, dùng trên GitHub Actions). Nếu WeasyPrint không khởi
động được (máy thiếu `libpango`), hệ thống **tự chuyển sang ReportLab** (thuần Python) để vẫn xuất đủ 3 bản PDF
với bố cục tương đương. Lần chuyển đổi được ghi rõ trong log.

---

## 3. Trang web & tải PDF

* Đọc `docs/data/index.json` (danh mục ngày, phiên, danh sách PDF theo ngôn ngữ) và `docs/data/YYYY-MM-DD.json`.
* Mỗi ngày có thanh **Tải báo cáo PDF** với ba liên kết ngắn **VI · EN · VI+EN**; có các trạng thái: đang chuẩn
  bị, chặn bấm lặp, báo lỗi kèm *Thử lại*, và nhãn *Chưa có* nếu ngày đó thiếu bản tương ứng. Đường dẫn lấy từ
  `index.json → reports[phiên][ngôn ngữ]`, tự lùi về khóa cũ `pdfs` với dữ liệu lịch sử.
* **Ngôn ngữ: mặc định tiếng Anh.** Nút VI ⇄ EN đổi tiêu đề trang, nhãn bộ lọc, tiêu đề & tóm tắt tin, nhãn
  chuyên mục, nhãn phiên, thông báo rỗng/lỗi và nhãn nút tải. Tên riêng, mã cổ phiếu, chỉ số (VN-Index,
  HOSE…) không bị dịch. Ngôn ngữ được ghi rõ trong liên kết (`&l=en` / `&l=vi`) nên link đã chia sẻ không đổi
  nghĩa; người đọc đã chọn tiếng Việt sẽ được nhớ (`localStorage`).
* **Thị trường (UAE / Việt Nam / …):** **thanh thị trường** dưới header có mỗi thị trường một nút kèm quốc kỳ
  và số tin. Trang chỉ hiện các chuyên mục của thị trường đó, rồi tới các chuyên mục tin vĩ mô toàn cầu dùng
  chung (tắt theo từng thị trường bằng `show_global: false`). Lựa chọn nằm trong liên kết (`&m=uae` /
  `&m=vn`), được nhớ trong `localStorage`, liên kết cũ (`?r=dom|intl`) vẫn dùng được; lần đầu vào trang mở
  `default` trong cấu hình (UAE). Tìm kiếm vẫn quét mọi thị trường. Thị trường khai báo trong
  `docs/config/markets.json` nên thêm thị trường mới không cần sửa mã — xem
  [`HUONG_DAN_THI_TRUONG.md`](HUONG_DAN_THI_TRUONG.md).
* **Nền theo thị trường:** mỗi thị trường có ảnh toàn màn hình nằm **sau** trang (`z-index: -1`, không nhận
  chuột), phủ một lớp màu nền của chính giao diện, đậm hơn phía sau cột đọc tin để chữ luôn rõ ở cả chế độ
  sáng và tối. Chuyển thị trường thì hai lớp ảnh chuyển mờ dần; điện thoại dùng ảnh nhẹ `image_mobile`; bật
  Tiết kiệm dữ liệu thì bỏ ảnh. Thiếu ảnh thì hiện màu nền dự phòng — trang không bao giờ hỏng. Bạn tự upload
  ảnh vào `docs/assets/backgrounds/`; hãy kiểm tra bản quyền từng ảnh và dùng trường `credit` để ghi nguồn.

### Chế độ song ngữ (`v=bi`)

Mỗi tin là **hai thẻ riêng** (VI trái, EN phải) cùng chiều cao; trong mỗi thẻ, các hàng neo theo từng dòng:
**nhãn → tiêu đề → tóm tắt → footer** (`--bi-head-lines`, do `biHtml()` ước lượng 1–4 dòng). Footer giữ giờ,
phiên và hành động thẳng hàng ở đáy thẻ. Ở màn hẹp (<768px) hai thẻ xếp dọc.

### Light / Dark / System

Ba nút trên header cho phép chọn trực tiếp **Light**, **Dark** hoặc **System** chỉ một lần bấm, không phải
chuyển qua các chế độ trung gian. `docs/theme.js` áp dụng lựa chọn trước khi tải CSS, ghi nhớ trong
`localStorage.theme` và theo `prefers-color-scheme` khi chọn System. Toàn bộ component website dùng token
Light/Dark trong `docs/design-tokens.css`; PDF báo cáo giữ giao diện sáng để in ấn và lưu trữ.

### Cảnh báo khi bản tin chưa cập nhật

Trang đối chiếu ngày mới nhất trong `data/index.json` với đồng hồ máy người đọc: nếu bản mới nhất cũ hơn
**30 giờ** (chạy 2 lần/ngày nên bình thường không quá 12 giờ), một dải cảnh báo nêu rõ bản gần nhất là bản
nào, giờ nào — để người đọc biết là *chưa có bản mới*, chứ không tưởng trang bị hỏng. Dải này ẩn khi in giấy
và không gọi mạng ngoài.

### Thiết kế (12/2026 — *Quiet Intelligence / Editorial Briefing*)

Hướng thiết kế: **nội dung dẫn dắt, công cụ lùi lại** — mặt báo tài chính, không phải bảng điều khiển quản trị.

* **Hai tầng thanh trên cùng.** Global bar (60 px, nền trắng): chỉ nhận diện + chuyển ngôn ngữ. Context bar:
  ô tìm kiếm, nút *Tìm kiếm*, nút *Bộ lọc*, bộ chuyển ngày ← `07/12/2026` →.
* **Bộ lọc nâng cao trong popover** (nguồn, phiên, khoảng ngày, phân biệt dấu): mở bằng *Bộ lọc*, đóng bằng
  `Esc`, bấm ra ngoài hoặc *Áp dụng*.
* **Thanh bên = timeline biên tập:** ngày cỡ 14 px, thứ màu dịu, số tin nhẹ; hai nhãn phiên thu nhỏ mỗi ngày
  (`S`/`C` bản tiếng Việt, `M`/`A` bản tiếng Anh). Nhãn **bật** khi phiên đó thật sự có tin (đọc `ed_counts`
  của `index.json`), **mờ + viền nét đứt** khi chưa có — không suy diễn dữ liệu.
* **Hero ngày:** ngày tháng là headline (serif, 26–32 px); *Cả ngày / Sáng / Chiều* là segmented summary dạng
  text + số tabular (số tin theo thị trường đang chọn).
* **News item:** panel kiểu GitHub dùng chung cho mọi thị trường (UAE và Việt Nam): nhãn
  `chuyên mục · nguồn` → **headline serif 19 px / 700 / 1.4 cho mọi tin** → summary 14 px màu dịu →
  footer có đường kẻ mảnh với giờ, phiên và hành động. Thẻ trắng, viền 1 px, bo 8 px, đệm 20 px.
* **Tiêu đề chuyên mục:** 25 px / 700, eyebrow in hoa, kẻ 2 px, nhãn đếm bên phải. Eyebrow của mục UAE là `UAE`.
* **Design tokens:** mọi màu / cỡ chữ / khoảng cách / bo góc / bóng đổ nằm trong `docs/design-tokens.css`;
  không còn `style="..."` inline hay mã màu hard-code trong component.
* **Trạng thái đầy đủ:** skeleton khi tải, trạng thái rỗng, lỗi + *Thử lại*, focus ring 2 px, hover.
* **Responsive:** ≥1280 px sidebar 272 px dính + cột đọc ≤ 780 px; 1024–1279 px sidebar 220 px; ≤1023 px
  sidebar thành dải ngày cuộn ngang; ≤767 px một cột, bộ lọc thành drawer toàn chiều rộng.
* Không gradient trang trí, không glassmorphism; chỉ transition 150–200 ms.
* **Dark mode** theo `prefers-color-scheme`, tôn trọng `prefers-reduced-motion`, contrast chữ ≥ 4.5:1.
* Không tải tài nguyên ngoài (không webfont, không CDN): trang chạy offline được.

### Lưu trữ (hosting)

Trang web là thư mục tĩnh **`docs/`** (`index.html`, `data/`, `pdf/`).

* **GitHub Pages:** *Settings → Pages → Source: GitHub Actions*. Các workflow deploy Pages sẽ báo lỗi
  `Get Pages site failed … Not Found` nếu chưa bật Pages.
* **Vercel:** import repo và đặt **Root Directory = `docs`**, Framework Preset *Other*, không có build command.
  **Đừng** chọn thư mục gốc của repo (Vercel nhận ra Python và cố build ứng dụng). Dữ liệu do GitHub Actions
  commit, Vercel tự deploy lại sau mỗi commit. Hãy kiểm tra điều khoản hiện hành của Vercel theo gói đang dùng
  (gói Hobby dành cho dùng cá nhân, phi thương mại) và xem có cần đặt trang ở chế độ riêng tư không.

---

## 4. Chạy trên máy cá nhân

```bash
# 1) Cài đặt
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt          # hoặc requirements-dev.txt nếu muốn chạy kiểm thử

# Linux: WeasyPrint cần thư viện hệ thống (nếu thiếu, sẽ tự dùng ReportLab)
sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 fonts-symbola

# 2) Biến môi trường (không có khóa nào được ghi trong mã nguồn)
export GEMINI_API_KEY="..."              # bắt buộc cho bước tóm tắt AI
export MEDIA_STACK_API_KEY="..."         # tùy chọn (nguồn Mediastack)

# 3) Lấy tin + tóm tắt, KHÔNG xuất PDF/kho/email
python main.py --build

# 4) Xuất PDF + lưu kho + (email nếu ENABLE_EMAIL=true)
python main.py --publish

# Hoặc chạy toàn bộ một lần: python main.py
```

Các chế độ hữu ích khác:

```bash
# Xuất lại PDF (cả 3 ngôn ngữ) cho một ngày từ kho — không lấy tin, không gọi AI
python main.py --only-pdf --date 2026-12-07 --lang vi,en,bilingual

# Xuất bù PDF tiếng Anh / song ngữ cho toàn bộ lịch sử
python tools/backfill_pdfs.py                      # bỏ qua file đã có
python tools/backfill_pdfs.py --from 2026-12-01 --force

# Dựng một báo cáo trực tiếp bằng CLI của pdf_report
python pdf_report.py --date 2026-12-07 --lang en --out /tmp/bao_cao_en.pdf

# Xem thử trang web tại http://localhost:8080
python -m http.server 8080 --directory docs

# Kiểm tra trực tiếp hai endpoint UAE (chỉ đọc; cần internet)
python -m tools.kiem_tra_nguon --mo-link
```

Ghi chú: `NGAY_XUAT_BAN=YYYY-MM-DD` và `PHIEN=sang|chieu` chốt ngày/phiên khi chạy hoặc thử; có thể dùng
`python main.py --build --date YYYY-MM-DD --edition sang|chieu` rồi lệnh `--publish` tương ứng. Nếu bỏ `--edition`,
selector chọn phiên đã đến lịch gần nhất. Actions variable `ENABLE_EMAIL=true` mới gửi email (mặc định tắt —
kiểm thử không bao giờ gửi thư thật).

---

## 5. Kiểm thử

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests/          # 246 test: PDF, kho, quy trình, nguồn UAE, chống trùng, bộ lọc, workflow…
node tests/frontend_test.js         # 97 test giao diện (cần Node.js >= 18)
python -m tools.soat_du_lieu        # soát chất lượng kho thật; --nghiem-khac = chỉ báo lỗi, thoát mã 1
python -m tools.kiem_tra_kho        # kho phải gọn (số file PDF, dung lượng, kích thước JSON ngày)
```

(Số liệu đo ngày 20/12/2026 với kho đã có dữ liệu; ở repo mới chưa có `docs/data` thì hai test phụ thuộc dữ liệu
thật được bỏ qua.) Các lớp kiểm thử này chạy tự động trên **mọi pull request** qua `ci.yml`. Workflow hằng
ngày cũng chạy test Python **trước** khi lấy tin, nên một file hỏng sẽ dừng lần chạy từ sớm.

### Soát chất lượng kho (`tools/soat_du_lieu.py`)

Đọc toàn bộ `docs/data/*.json` và phân loại phát hiện thành **lỗi** (chặn merge) và **cảnh báo**:

| Mức | Mã | Nghĩa |
|---|---|---|
| Lỗi | `thieu_tieu_de`, `thieu_tom_tat` | tin tiếng Việt thiếu nội dung |
| Lỗi | `thieu_title_en`, `thieu_summary_en` | thiếu bản dịch tiếng Anh |
| Lỗi | `loi_api`, `loi_api_en` | còn câu thay thế do AI lỗi (`Lỗi xử lý API.`, `No summary available.`…) |
| Lỗi | `chua_dich` | bản tiếng Anh còn nguyên tiếng Việt (≥ 6 dấu, hoặc ≥ 15% ký tự có dấu) |
| Lỗi | `index_thieu`, `index_thua`, `ngay_rong` | `index.json` lệch với file ngày, hoặc file ngày rỗng |
| Cảnh báo | `trung_tieu_de` | cùng một tin nằm ở cả phiên sáng và chiều |

### Các tệp kiểm thử

* `tests/test_pdf_report.py` — mô hình đa ngữ, tách nội dung vi/en, không in chuỗi lỗi API, thoát HTML, PDF hợp
  lệ, dấu tiếng Việt, link bấm được, báo cáo 300 tin, tên file duy nhất, dữ liệu thật trong repo (bỏ qua nếu
  repo chưa có `docs/data`).
* `tests/test_archive.py` — gộp tin giữa 2 phiên không mất tin, chống trùng link, lưu 3 PDF theo ngôn ngữ, `index.json`.
* `tests/test_pipeline.py` — chạy `dang_ban_tin()` với AI/mạng/Drive/email giả lập: đủ 3 PDF và `index.json`;
  lỗi một ngôn ngữ không mất ngôn ngữ khác; không hardcode khóa.
* `tests/test_uae_sources.py`, `tests/test_dedup.py`, `tests/test_uae_pipeline.py` — bộ đọc UAE, chống trùng,
  loại theo chuyên mục của báo, chạy đầu-cuối offline. **Mọi dữ liệu API trong các test này là dữ liệu giả
  lập (mock)**; fixture Gulf News dựng từ cấu trúc thấy trên ảnh chụp cộng các tên trường phổ biến, nên không
  chứng minh API thật trả đúng như vậy (dùng `tools/kiem_tra_nguon.py` để kiểm tra).
* `tests/test_signal_filter.py`, `tests/test_schema_migration.py`, `tests/test_source_registry.py` — bộ lọc,
  schema cộng thêm, Source Registry.
* `tests/test_daily_news_target.py`, `tests/test_workflows.py` — chọn đúng ngày/phiên sau nửa đêm, lịch dự phòng
  và cấu trúc workflow. Test đọc `.github/workflows/daily_news.yml` nên hai file này phải được cập nhật cùng lúc.
* `tests/frontend_test.js` — giao diện: khối tải 3 ngôn ngữ, `pdfCho()`, nhãn theo ngôn ngữ, mặc định tiếng Anh,
  chuyển thị trường (lọc tin, số đếm, liên kết, lớp nền), `ed_counts`, nhãn S/C ↔ M/A, token.
* `tests/test_markets.py` — kiểm `docs/config/markets.json`: id duy nhất, chuyên mục có thật, cờ SVG, cấu hình nền an toàn, dung lượng ảnh khi đã upload.

Kiểm thử **không** gọi Gemini, không gọi mạng, không gửi email, không tiêu tốn credit API.

### Bản tiếng Anh thiếu tóm tắt thì hiển thị thế nào?
Tin quốc tế lấy từ AP, BBC, Politico… vốn đã có tiêu đề tiếng Anh; tiêu đề đó được ghi thẳng vào `title_en`
(`translate_en.py`, hoặc `python tools/backfill_title_en.py` cho kho cũ — chép nguyên văn, không gọi AI). Nếu
một tin **chưa có `summary_en`**, trang bản tiếng Anh hiển thị dòng *“The English summary for this story is not
ready yet…”* cùng nhãn *Not translated* — **không** hiển thị tóm tắt tiếng Việt thay thế. Workflow **Dich bu
tieng Anh cho tin cu** (`dich_bu_tieng_anh.yml`) sẽ dịch bù.

**Vì sao tin lại bị bỏ sót?** Bản dịch xử lý theo lô 25 tin/lần gọi Gemini. Một lô lỗi bị bỏ qua; hai lô liên
tiếp lỗi thì dừng. Cách khắc phục: (1) "đã dịch" chỉ tính khi bản dịch **có chữ và không phải tiếng Việt**;
(2) ngày còn thiếu bản dịch được ghi vào `docs/data/_cho_dich.json`, lần sau xử lý **trước**, từ cũ đến mới;
(3) `_cho_dich.json` không khớp mẫu `YYYY-MM-DD.json` nên không bị coi là một ngày dữ liệu.

### Bảo trì kho (`tools/don_kho.py`)

```bash
python -m tools.don_kho --xem-truoc                       # xem sẽ làm gì, không ghi
python -m tools.don_kho --khu-trung-tin --ca-muc          # gộp tin trùng
python -m tools.don_kho --don-pdf --giu-ngay 60           # giữ PDF 60 ngày gần nhất
```

* **Gộp tin trùng:** cùng tiêu đề (đã bỏ dấu, bỏ đuôi kiểu ` - VnExpress`) hoặc cùng link sau khi chuẩn hoá,
  **và** tóm tắt không mâu thuẫn. Bản của phiên sớm hơn được giữ, chỗ trống (giờ, bản dịch) được bổ sung từ
  bản sao. Hai tin cùng tiêu đề nhưng tóm tắt khác hẳn thì giữ cả hai.
* **Dọn PDF:** file cũ hơn 60 ngày bị xoá khỏi Git và ghi sổ vào `docs/data/_pdf_luu_tru.json`. Dữ liệu bản tin
  trong `docs/data` **không bị xoá**.
* `tools/kiem_tra_kho.py` chặn trên CI khi vượt 700 file PDF / 120 MB / 400 KB mỗi ngày.

### Kho lạnh PDF — PDF cũ vẫn tải được (`tools/kho_lanh.py`)

Trước khi xoá, PDF được đưa lên **GitHub Release** theo tháng (`pdf-YYYY-MM`):

```bash
python -m tools.khoi_phuc_pdf              # lấy lại PDF đã dọn TỪ LỊCH SỬ GIT (bản gốc, không dựng lại)
python -m tools.kho_lanh --luu-tru         # đóng gói theo tháng + upload Release + ghi sổ
python -m tools.kho_lanh --kiem-tra-link   # kiểm chứng mọi URL trong sổ đều có asset thật
python -m tools.kho_lanh --nap-lai         # tải toàn bộ PDF đã lưu trữ về docs/pdf
```

Sổ `docs/data/_pdf_luu_tru.json` ghi tháng, ngày, tên file, URL tải. Trang web nạp sổ này và hiện nút `Lưu
trữ` thay cho “Chưa có bản PDF”. Thứ tự trong `don_kho.yml`: **lưu trữ trước, xoá sau**.

---

## 5b. Nguồn tin UAE (Gulf News, Khaleej Times, WAM, Emirates247), lọc và chống trùng lặp

* Khai báo trong `config/news_sources.yaml` (`uae_gulf_news`, `uae_khaleej_times`, `uae_wam_latest`, `uae_wam_emirates`, `uae_emirates247_trending`, `uae_emirates247_featured`); bộ đọc ở `uae_sources.py`;
  chống trùng ở `dedup.py`.
* **WAM (Thông tấn xã Emirates)** dùng hai endpoint JSON công khai (`…GetViewByUrl?url=en/list/latest-news` và
  `…?url=en/category/emirates-news`). Cấu trúc mới chỉ biết qua ảnh chụp, link bài **suy ra** từ `urlSlug`, điều khoản
  sử dụng của WAM **chưa kiểm tra** (UNVERIFIED). Tắt khẩn cấp: `NEWS_SOURCES_DISABLED=uae_wam_latest,uae_wam_emirates`.
* **Emirates247** dùng `…/api/trending` và `…/api/featured-articles`. Hai feed không có đoạn mô tả nên tóm tắt AI chỉ dựa
  vào tiêu đề (1–2 câu). `pubDate` của feed trending không có múi giờ và được **giả định** là giờ UAE (UTC+4); link của feed
  featured ghép từ `permalinkPath` (suy ra). Điều khoản sử dụng chưa kiểm tra (UNVERIFIED). Tắt khẩn cấp:
  `NEWS_SOURCES_DISABLED=uae_emirates247_trending,uae_emirates247_featured`.
* **Prompt tóm tắt** tin UAE nằm ở `config/prompts/uae_summary.md` (2–3 câu, không bịa; 1–2 câu khi nguồn chỉ có tiêu đề).
  Chỉnh file này là đủ, không cần sửa code.
* **Chỉ lưu siêu dữ liệu:** tiêu đề, mô tả ngắn (≤ 300 ký tự), tác giả, giờ đăng, tên báo và link về bài gốc.
  Không bao giờ lưu hay hiển thị toàn văn.
* **Chống trùng 3 tầng:** trong một lần thu thập (cùng id / cùng URL sau khi bỏ tham số theo dõi / tiêu đề gần
  giống), so với 14 ngày đã lưu trong kho, và theo độ mới (bỏ bài đăng quá 48 giờ). Cùng một tin từ hai báo thì
  giữ một bài và ghi báo còn lại vào `related_articles`; tin liên quan thì giữ cả hai. Tin bị bỏ kèm lý do nằm
  trong `docs/data/_loai/<ngày>.json`.
* **Bộ lọc tín hiệu đầu tư** chạy trước khi gọi Gemini (`filter_policy: keep_only`; chỉnh
  `config/editorial_filter.yaml`). **Bộ lọc theo chuyên mục của báo** (`exclude_sections` trong YAML) loại tin mà
  chính tờ báo gán nhãn thể thao, giải trí, lối sống… trước mọi bước xét từ khóa.
* **Trạng thái từng nguồn** (`docs/data/_nguon_trang_thai.json`): nguồn trả dữ liệu mà bộ đọc không đọc được sẽ
  được ghi là lỗi cấu trúc — không im lặng, không bịa tin. Nguồn chưa cấu hình giữ trạng thái DISABLED.
* **Tắt khẩn cấp** không cần sửa code: đặt `NEWS_SOURCES_DISABLED=uae_gulf_news,uae_khaleej_times` (hoặc
  `enabled: false` trong YAML).
* **Giới hạn cần biết:** đây là các endpoint JSON nội bộ của website, **không phải API công khai có tài liệu**;
  cấu trúc Gulf News **chưa được xác minh** (đọc phòng thủ); link bài Khaleej Times được ghép từ `slug` (phản
  hồi mẫu không có `url`). Điều khoản của Gulf News hạn chế sao chép/đăng lại và ghi *non-commercial use only*,
  mọi dùng khác cần văn bản cho phép của chủ sở hữu — hãy đọc ghi chú `note` của từng nguồn và xin phép trước
  khi dùng thương mại. Điều khoản của Khaleej Times chưa tìm thấy; `robots.txt` của cả hai chưa kiểm tra. Chạy
  `python -m tools.kiem_tra_nguon --mo-link` để xem HTTP status, tỷ lệ trường dữ liệu và quy tắc `robots.txt`.

### Chế độ của bộ lọc biên tập

`mode` trong `config/editorial_filter.yaml`: `off` (không làm gì) · `shadow` (mặc định: chỉ gắn nhãn `lane`,
`loc`, `loc_ly_do` cho từng tin) · `enforce` (loại tin `drop` và ghi vào `docs/data/_loai/`). Tin `review` không
bao giờ bị loại ở tầng này. Nguồn UAE áp dụng chính sách `keep_only` riêng của chúng.

---

## 6. Tự động hoá (GitHub Actions)

| Workflow | Kích hoạt | Việc làm |
|---|---|---|
| `daily_news.yml` | `workflow_dispatch` + lịch `schedule` dự phòng (07:50/16:20 giờ VN); cron-job.org có thể gọi lúc 8h00/17h00 | Preflight chốt ngày/phiên và bỏ qua bản trùng → cài đặt → **chạy kiểm thử** → `--build` → `--publish` (3 PDF, kho, email nếu bật) → commit đúng target → deploy Pages. |
| `dich_bu_tieng_anh.yml` | Chạy tay | Dịch bù số lớn tin cũ → commit `docs/data` → deploy Pages |
| `xuat_bu_pdf.yml` | Chạy tay | Xuất bù PDF tiếng Anh / song ngữ cho khoảng ngày |
| `ci.yml` | Mọi pull request + push lên `main` | Test giao diện + test Python + soát kho + kiểm tra "kho gọn". **Không** gọi AI, không cần secret. |
| `don_kho.yml` | Theo lịch (thứ Hai 03:00 UTC) + chạy tay | **Lưu trữ PDF cũ lên Release trước**, rồi mới dọn khỏi Git; gộp tin trùng |
| `kho_lanh.yml` | Chạy tay | Đưa PDF cũ lên GitHub Release theo tháng, ghi sổ, kiểm chứng link |
| `canh_bao_that_bai.yml` | Khi một workflow trên kết thúc | Tự mở Issue (`canh-bao-tu-dong`) kèm log + cách xử lý khi workflow đỏ; **tự đóng** khi chạy thành công lại |

### Cài cron-job.org (trình kích hoạt chính)

Tạo job **POST** tới
`https://api.github.com/repos/<CHỦ_SỞ_HỮU>/<TÊN_REPO>/actions/workflows/daily_news.yml/dispatches`, body
`{"ref":"main"}`, header `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
`X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`; lịch giờ **8** và **17**, phút **0**,
theo giờ Việt Nam. Token là fine-grained personal access token giới hạn cho đúng repo này với quyền *Actions:
Read and write*. HTTP **204** nghĩa là GitHub đã nhận lệnh, không đảm bảo lần chạy thành công. Không bao giờ
commit token. cron-job.org vẫn là trình kích hoạt chính, nhưng repo đã có lịch `schedule:` dự phòng; nếu job bị tạm
dừng, bị xóa hoặc token hết hạn, hãy kiểm tra cả lịch sử cron-job.org (HTTP 204) và các run theo lịch/thủ công
trong Actions khi thiếu một ngày. Preflight bỏ qua phiên đã có trong kho để tránh chạy trùng.

Quy tắc chịu lỗi: một nguồn tin lỗi, một lần gọi Gemini lỗi, một ngôn ngữ PDF lỗi, Drive hay email lỗi **chỉ
được ghi log** — PDF đã tạo và dữ liệu đã lưu vẫn nguyên vẹn (riêng lỗi ghi kho dữ liệu thì job báo đỏ, vì mọi
bước sau đều dựa trên kho).

---

## 7. Cấu hình (biến môi trường / GitHub Secrets)

| Tên | Bắt buộc | Dùng cho |
|---|---|---|
| `GEMINI_API_KEY` | ✅ | Tóm tắt AI + dịch tiếng Anh (khóa từ Google AI Studio; gói miễn phí có giới hạn lượt gọi) |
| `MEDIA_STACK_API_KEY` | ⬜ | Nguồn Mediastack (thiếu thì bỏ qua nguồn này) |
| `NEWS_SOURCES_DISABLED` | ⬜ | Danh sách `source_id` cách nhau bằng dấu phẩy để tắt nguồn lúc chạy |
| `ENABLE_EMAIL` (Actions variable) | ⬜ | `"true"` để bật gửi email (mặc định tắt) |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `RECIPIENT_EMAILS` | ⬜ | Gửi email (Bcc) kèm PDF |
| `GDRIVE_SERVICE_ACCOUNT_JSON`, `GDRIVE_FOLDER_ID` | ⬜ | Upload PDF lên Google Drive |
| `PHIEN` | ⬜ | Ép phiên `sang` / `chieu` khi chạy thử |
| `NGAY_XUAT_BAN` | ⬜ | Chốt ngày kho `YYYY-MM-DD`; workflow preflight thường tự điền |

Không có khóa/mật khẩu nào nằm trong mã nguồn; giá trị nhạy cảm đọc từ biến môi trường và không in ra log. Hai
endpoint Gulf News và Khaleej Times không cần khóa API. Lưu ý: nội dung gửi tới Gemini ở gói miễn phí có thể
được Google dùng để cải thiện sản phẩm — chỉ gửi tin công khai, không gửi dữ liệu khách hàng.

---

## 8. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Workflow lỗi `Could not open requirements-dev.txt` | Repo thiếu file này | Chép `requirements-dev.txt` từ gói mã nguồn vào thư mục gốc repo |
| Test lỗi trong `test_workflows.py` liên quan `schedule` hoặc `workflow_dispatch` | `tests/test_workflows.py` và `.github/workflows/daily_news.yml` không đồng bộ | Cập nhật cả hai cùng lúc; workflow phải giữ input ngày/phiên và hai slot lịch dự phòng |
| Một ngày không có bản tin | cron-job.org không gọi, GitHub từ chối lệnh gọi, hoặc lịch trong repo bị tắt | Xem lịch sử cron-job.org và các run theo lịch/thủ công trong Actions; chạy lại bằng *Run workflow*, chọn rõ `date` + `edition` nếu cần |
| `deploy-site` lỗi `Get Pages site failed … Not Found` | Chưa bật GitHub Pages | *Settings → Pages → Source: GitHub Actions*, rồi chạy lại job lỗi |
| Test lỗi `No such file … docs/data` ở repo mới | Chưa có kho dữ liệu | Dùng bản `tests/test_pdf_report.py` và `tools/kiem_tra_kho.py` mới (đã tự bỏ qua / cô lập đúng) |
| Mục UAE trống hoặc một nguồn báo lỗi | Endpoint đổi, bị chặn, hoặc mọi tin đều bị lọc | Xem các dòng `[UAE]` ở bước *Buoc 1*; chạy `python -m tools.kiem_tra_nguon --mo-link`; xem `docs/data/_loai/<ngày>.json` để biết vì sao tin bị bỏ |
| Tin thể thao / lối sống lọt vào tin UAE | Chuyên mục chưa có trong `exclude_sections` | Thêm tên chuyên mục của báo vào `exclude_sections` trong `config/news_sources.yaml` |
| Bản tiếng Anh thiếu tin | Tin chưa được dịch (`translate_en.py` chưa chạy tới hoặc hết hạn mức Gemini) | Xem số "bỏ qua" ở bìa PDF; chạy workflow “Dich bu tieng Anh” hoặc `python dich_bu.py`, rồi `python main.py --only-pdf --date YYYY-MM-DD --lang en` |
| Log báo "WeasyPrint không dùng được" | Máy thiếu `libpango` | Không sao: đã tự dùng ReportLab. Muốn dùng WeasyPrint thì cài `libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0` |
| Nút tải báo "Chưa có cho ngày này" | Ngày đó chưa có PDF cho ngôn ngữ tương ứng | `python tools/backfill_pdfs.py --from <ngày>` (không gọi AI) |
| PDF trống | Ngày đó chưa có tin, hoặc tất cả tin đều thiếu bản dịch (bản `en`) | Kiểm tra `docs/data/<ngày>.json`; xem số tin bị bỏ trong log |
| Trang web không thấy ngày mới | `index.json` chưa cập nhật | `python archive.py --rebuild-index` |
| Gemini liên tục lỗi 429 | Hết hạn mức | Hệ thống đã có ngân sách chờ + thử lại; tin lỗi được lưu và tự tóm tắt lại ở lần chạy sau |
| cron-job.org trả 401 / 403 / 404 / 422 | Token sai hoặc hết hạn / thiếu quyền *Actions* / sai chủ-repo-file / sai tên nhánh | Tạo lại token với *Actions: Read and write*; kiểm tra URL và `ref` trong body |

---

## 9. Yêu cầu hệ thống

* Python 3.9+ (khuyến nghị 3.11; các module UAE dùng `zoneinfo`), Node.js ≥ 18 (chỉ để chạy kiểm thử giao diện).
* API key Gemini ([Google AI Studio](https://aistudio.google.com/api-keys)); tùy chọn MediaStack.
* Cấu hình SMTP Gmail (App Password) nếu dùng email.

Chi tiết cài đặt từng bước (tạo repo, App Password, Service Account, Secrets): xem
[`HUONG_DAN_CAI_DAT.md`](HUONG_DAN_CAI_DAT.md).
