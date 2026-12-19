# 📰 Daily News — Báo cáo tin tức thị trường song ngữ (Việt / Anh)

**Daily News** là hệ thống tự động thu thập, tóm tắt bằng AI và xuất bản tin tức tài chính – kinh tế
hai ngôn ngữ **Việt / Anh**, kèm **ba phiên bản PDF** (tiếng Việt, tiếng Anh, song ngữ) và trang web
tra cứu toàn bộ lịch sử bản tin.

Hệ thống tự chạy 2 lần mỗi ngày (khoảng **7h30** và **16h30**, giờ Việt Nam): lấy tin → tóm tắt AI →
lưu kho → xuất 3 PDF → cập nhật trang web (GitHub Pages). Email và Google Drive là tùy chọn.

---

## 1. Kiến trúc & luồng dữ liệu

```
Nguồn tin                  Xử lý                        Kho (nguồn duy nhất)          Xuất bản
──────────────────────────────────────────────────────────────────────────────────────────────────
Google News RSS (VN)  ┐                              ┌─→ docs/data/YYYY-MM-DD.json ─→ trang web (index.html)
Google News RSS (EN)  ├→ thu thập → gộp → tóm tắt   │   (sections / items,          │   + tìm kiếm lịch sử
CafeF, CafeBiz        │   Gemini (tiếng Việt)       │    title, summary,            │
MediaStack (EN)       │                            │    title_en, summary_en)      └─→ PDF tiếng Việt
Fed, ECB (RSS)        ┘                            │        │                          PDF tiếng Anh
                                                   │        │                          PDF song ngữ
                              docs/data/index.json ┘        │                        docs/pdf/YYYY-MM-DD-<phiên>[-en|-bi].pdf
                                                             ↓
                                              pdf_report.py đọc KHO → dựng 3 PDF
```

Điểm cốt lõi của thiết kế hiện tại: **PDF được dựng từ chính kho dữ liệu mà trang web đang hiển thị**
(`docs/data/YYYY-MM-DD.json`), không phải từ 5 bảng CSV rời rạc. Nhờ vậy:

* Bản tiếng Việt và bản tiếng Anh luôn khớp nội dung (cùng một kho, cùng một thời điểm).
* Bản tiếng Anh in `title_en` / `summary_en` do `translate_en.py` tạo ra — **không dịch lại từ PDF tiếng Việt**.
* Tin thiếu bản dịch chỉ bị bỏ khỏi bản tiếng Anh (và được đếm minh bạch trong metadata), không bao giờ
  in tiếng Việt vào báo cáo tiếng Anh.

### Các module

| Tệp | Vai trò |
|---|---|
| `main.py` | Thu thập tin (Google News, CafeF, CafeBiz, MediaStack, Fed/ECB), gọi Gemini tóm tắt, điều phối quy trình xuất bản |
| `archive.py` | Kho lưu trữ: gộp tin theo ngày/phiên, `index.json`, lưu PDF theo ngôn ngữ (`docs/pdf/`) |
| `translate_en.py` | Dịch bổ sung `title_en` / `summary_en` cho kho (chỉ dịch phần còn thiếu, có giới hạn & chống lặp) |
| `tom_tat_lai.py` | Tự tóm tắt lại các tin bị lỗi API ở lần chạy trước (có giới hạn số lần thử) |
| **`pdf_report.py`** | **Nguồn duy nhất dựng PDF**: mô hình dữ liệu đa ngữ + 3 chế độ `vi` / `en` / `bilingual` |
| `dich_bu.py` | Script + workflow chạy tay để dịch bù số lớn tin cũ |
| `tools/backfill_pdfs.py` | Xuất bù PDF tiếng Anh / song ngữ cho các ngày đã có trong kho |
| `docs/index.html` | Trang web (GitHub Pages): đọc `data/index.json` + `data/YYYY-MM-DD.json`, chuyển ngôn ngữ, tải 3 bản PDF |
| `docs/design-tokens.css` | Toàn bộ token thiết kế (màu, chữ, khoảng cách, bo góc, bóng đổ) của trang web |
| `tests/` | Kiểm thử PDF, kho lưu trữ, quy trình, giao diện (không gọi mạng/AI) |

---

## 2. Ba phiên bản PDF

| Phiên bản | Nội dung | Tên file khi tạo | Lưu trong kho |
|---|---|---|---|
| Tiếng Việt | **BÁO CÁO PHÂN TÍCH TIN TỨC THỊ TRƯỜNG** (có Tóm tắt điều hành) | `Daily_News_Vietnamese_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<sang\|chieu>.pdf` |
| Tiếng Anh | **DAILY GLOBAL NEWS BRIEFING** | `Daily_News_English_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<phiên>-en.pdf` |
| Song ngữ | Phần tiếng Việt + phần tiếng Anh trong **một** file | `Daily_News_Bilingual_YYYY-MM-DD_HHMMSS.pdf` | `docs/pdf/YYYY-MM-DD-<phiên>-bi.pdf` |

Tên file có giờ–phút–giây nên **không bao giờ ghi đè báo cáo cũ**. Đường dẫn PDF tiếng Việt trong
`docs/pdf/` giữ đúng quy ước cũ (`YYYY-MM-DD-sang.pdf`) để mọi link đã phát hành vẫn dùng được.

### Bố cục PDF (giống nhau ở cả ba phiên bản)

1. **Bìa**: khối thương hiệu *DN · DAILY NEWS*, tiêu đề báo cáo, phụ đề, phiên + ngày dữ liệu, giờ tạo
   (GMT+7), ba ô số liệu (tổng số tin · số chuyên mục · phiên bản), **mục lục** và dòng nguồn dữ liệu.
2. **Tóm tắt điều hành / Executive Summary** — chia **hai khối riêng**: *Tóm tắt tin trong nước*
   (PHẦN I · TRONG NƯỚC / PART 1 · VIETNAM) và *Tóm tắt tin thế giới* (PHẦN II · QUỐC TẾ /
   PART 2 · INTERNATIONAL). Mỗi khối có số tin phù hợp, số chuyên mục và 4 **tiêu đề đáng chú ý**
   (bấm mở bài gốc). Câu mở đầu và các con số đều lấy từ dữ liệu đếm được.
   Tóm tắt **chỉ dành cho nhà đầu tư**: tin vĩ mô – kinh tế – doanh nghiệp được đẩy lên trước, tin
   xã hội / hình sự / giải trí / thể thao / thời tiết bị loại khỏi phần tóm tắt (số tin bị loại được
   ghi ngay dưới câu mở đầu). Bảng chi tiết phía sau **giữ nguyên đủ tin** nhưng cũng xếp tin kinh tế
   lên đầu mỗi chuyên mục. Quy tắc lọc là thuần từ khóa, tất định, không gọi AI — xem `tin_phu_hop()`
   và `diem_uu_tien()` trong `pdf_report.py`; trang web dùng bộ quy tắc tương đương (`rankItem()`).
3. **Các phần** (PHẦN I / PHẦN II, *PART 1 · VIETNAM* / *PART 2 · INTERNATIONAL*) và từng chuyên mục.
4. **Thông tin tạo báo cáo**: ngày dữ liệu, phiên, ngôn ngữ, giờ tạo, số tin, số tin bị bỏ, múi giờ, nguồn.

Mỗi tin gồm: giờ đăng (giờ VN), nhãn chuyên mục, **tiêu đề — đã gắn chìm link tới bài gốc**, nguồn báo,
tóm tắt AI. Không có trang "danh mục link" riêng: toàn bộ đường dẫn nằm ngay trong tiêu đề (và trong
mục *tiêu đề đáng chú ý*), nên bản PDF gọn và sạch hơn — không còn chuỗi URL dài hiển thị trên trang.

Nội dung tiếng Việt và tiếng Anh dùng **cùng một bố cục**; bản song ngữ là phần tiếng Việt nối tiếp
phần tiếng Anh trong một tệp. Tin chưa có bản dịch **không** xuất hiện trong bản tiếng Anh; số lượng
bị bỏ được ghi ở bìa và trang thông tin.

### Yêu cầu kỹ thuật đã đáp ứng

* Unicode + dấu tiếng Việt: dùng font Unicode (Times New Roman/DejaVu) — đã kiểm thử bằng cách trích
  xuất text từ PDF.
* Bảng không tràn trang, tiêu đề/tóm tắt dài tự xuống dòng; dòng không bị cắt giữa hai trang.
* Link gốc bấm được (annotation `/URI`) và **gắn chìm trong tiêu đề**, không in URL thô ra trang.
* Số trang + header/footer trên mọi trang (trừ bìa).
* Mọi ngày giờ hiển thị theo `Asia/Ho_Chi_Minh` (GMT+7).
* Báo cáo lớn (kiểm thử với 300 tin dài) vẫn xuất được, không hỏng bố cục.

### Hai bộ dựng PDF

`pdf_report.py` ưu tiên **WeasyPrint** (HTML/CSS → PDF, dùng trên GitHub Actions). Nếu WeasyPrint không
khởi động được (máy thiếu `libpango`), hệ thống **tự chuyển sang ReportLab** (thuần Python) để vẫn xuất
đủ 3 bản PDF — cùng dữ liệu, cùng bố cục tương đương. Lần chuyển đổi được ghi rõ trong log.

---

## 3. Trang web & tải PDF

* Đọc `docs/data/index.json` (danh mục ngày, phiên, danh sách PDF theo ngôn ngữ) và
  `docs/data/YYYY-MM-DD.json`.
* Mỗi ngày có thanh hành động phụ **Tải báo cáo PDF** ngay dưới phần tóm tắt ngày, với ba liên kết
  ngắn **VI · EN · VI+EN**. Trạng thái: đang chuẩn bị tệp, chặn bấm lặp, báo lỗi kèm nút *Thử lại*,
  và nhãn *Chưa có* nếu ngày đó thiếu bản tương ứng.
  * Đường dẫn lấy từ `index.json → reports[phiên][ngôn ngữ]`; tự lùi về khóa cũ `pdfs` (tiếng Việt)
    với dữ liệu lịch sử đã phát hành.
* Chuyển ngôn ngữ **VI ⇄ EN** đổi cả: tiêu đề trang, nhãn bộ lọc, tiêu đề & tóm tắt tin, nhãn chuyên
  mục, nhãn phiên, thông báo rỗng/lỗi, và **nhãn nút tải**. Tên riêng, mã cổ phiếu, chỉ số
  (VN-Index, HOSE…) không bị dịch.

### Chế độ song ngữ (`v=bi`)

Mỗi tin là **hai thẻ riêng** (VI trái, EN phải) cùng chiều cao; bên trong mỗi thẻ, các hàng được
neo theo từng dòng: **nhãn → tiêu đề → tóm tắt → hàng nút**. Tiêu đề ngắn của bên này được kéo cao
bằng tiêu đề dài của bên kia nhờ `--bi-head-lines` (do `biHtml()` ước lượng số dòng, 1–4), nên
tóm tắt và hàng nút hai cột luôn nằm trên cùng một đường kẻ. Ở màn hẹp (<768px) hai thẻ xếp dọc.

### Cảnh báo khi bản tin chưa cập nhật

Trang tự đối chiếu ngày mới nhất trong `data/index.json` với đồng hồ máy người đọc: nếu bản mới nhất
đã cũ hơn **30 giờ** (bản tin chạy 2 lần/ngày nên bình thường không bao giờ quá 12 giờ), một dải cảnh
báo nhỏ hiện phía trên nội dung, nêu rõ bản gần nhất là bản nào và giờ nào. Mục đích: người đọc biết
là *chưa có bản mới*, chứ không tưởng trang bị hỏng. Dải này ẩn khi in giấy và không gọi mạng ngoài.

### Thiết kế (bản 12/2026, tinh chỉnh vòng 13 — *Quiet Intelligence / Editorial Briefing*)

Hướng thiết kế: **nội dung dẫn dắt, công cụ lùi lại**. Giao diện là một mặt báo tài chính, không phải
bảng điều khiển quản trị.

* **Hai tầng thanh trên cùng.** Tầng 1 (global bar, 60 px, nền trắng) chỉ có nhận diện + chuyển ngôn
  ngữ. Tầng 2 (context bar) chỉ có ô tìm kiếm, nút *Tìm kiếm*, nút *Bộ lọc* và bộ chuyển ngày
  ← `07/12/2026` →. Không còn khối xanh đậm, không còn 7–8 control hiện thường trực.
* **Bộ lọc nâng cao trong popover** (nguồn, phiên, khoảng ngày, phân biệt dấu): mở bằng nút *Bộ lọc*,
  đóng bằng `Esc`, bấm ra ngoài hoặc nút *Áp dụng*.
* **Thanh bên là timeline biên tập**: ngày cỡ 14 px + thứ màu dịu + số tin dạng text nhẹ. Mỗi ngày có
  hai nhãn phiên thu nhỏ đặt trước số tin (vòng 13 đưa trở lại theo yêu cầu): `S` / `C` ở bản
  tiếng Việt, `M` / `A` ở bản tiếng Anh, kèm tooltip “Đã có / Chưa có tin buổi sáng (chiều)”. Nhãn
  **bật** khi phiên đó thật sự có tin trong ngày (đọc `ed_counts` của `index.json`), **mờ + viền nét
  đứt** khi chưa có — không suy diễn dữ liệu. Ngày có bản dịch tiếng Anh/PDF được đánh dấu bằng một
  chấm nhỏ. Ngày đang xem dùng nền tonal nhẹ + vạch nhấn 2 px bên trái.
* **Hero ngày**: ngày tháng là headline (serif, 26–32 px), nhãn *BẢN TIN THỊ TRƯỜNG* là eyebrow nhỏ;
  ba phiên *Cả ngày / Sáng / Chiều* là segmented summary dạng text + số liệu tabular, không phải ba card.
  Cùng hàng đó, bên phải là **bộ chuyển khu vực** *Tất cả / Trong nước / Quốc tế* (`?r=dom|intl`) kèm số
  tin từng khu vực; bộ lọc trong popover *Lọc tin* có đúng ba lựa chọn ấy và luôn đồng bộ hai chiều.
* **News item**: `chuyên mục · nguồn · giờ · phiên` ở dòng metadata 11 px → **headline serif 19 px /
  700 / 1.4 cho mọi tin** (không còn tin đầu to hơn) → summary 14 px màu dịu. Mỗi tin là một **thẻ
  trắng** (`--color-surface`, viền 1 px `#E2E8F0`, bo 8 px, đệm 20 px, cách nhau 16 px); hover 200 ms:
  viền `#CBD5E1`, đổ bóng `0 4px 12px rgba(15,23,42,.05)`, nổi 1 px; tiêu đề đổi màu nhấn + gạch chân.
* **Tiêu đề chuyên mục**: 25 px / 700, eyebrow in hoa (`TRONG NƯỚC` / `DOMESTIC`), đường kẻ 2 px dưới
  cả hàng, nhãn đếm `35 tin` bên phải.
* **Design tokens**: mọi màu / cỡ chữ / khoảng cách / bo góc / bóng đổ nằm trong
  `docs/design-tokens.css`; **không còn `style="..."` inline hay mã màu hard-code** trong component.
  Button & input bo 6 px, card/modal 12 px, không dùng pill button cho action.
* **Trạng thái đầy đủ**: skeleton khi tải (không spinner toàn trang), empty („Không có bản tin cho ngày
  này" + CTA về ngày gần nhất), error (thông báo + *Thử lại*), focus ring 2 px `--color-accent` cho mọi
  phần tử tương tác, hover cho item/button/link.
* **Responsive**: ≥1280 px sidebar 272 px dính + cột đọc tối đa 780 px; 1024–1279 px sidebar 220 px;
  ≤1023 px sidebar thành dải ngày cuộn ngang phía trên nội dung; ≤767 px một cột, bộ lọc thành drawer
  toàn chiều rộng, không tràn ngang.
* Không gradient trang trí, không glassmorphism, không animation xuất hiện; chỉ transition 150–200 ms
  cho hover/focus.
* **Dark mode** theo `prefers-color-scheme` (chỉ đổi giá trị token), tôn trọng `prefers-reduced-motion`,
  contrast chữ ≥ 4.5:1 (đã tính: `--color-text-muted` #64748B = 4.76:1 trên trắng).
* Không tải tài nguyên ngoài (không webfont, không CDN): trang chạy offline được.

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

# Xem thử trang web tại địa chỉ http://localhost:8080
python -m http.server 8080 --directory docs
```

Ghi chú: `PHIEN=sang|chieu` ép phiên khi chạy thử; `ENABLE_EMAIL=true` mới gửi email
(mặc định tắt — kiểm thử không bao giờ gửi thư thật).

---

## 5. Kiểm thử

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests/          # 99 test: PDF, kho lưu trữ, quy trình, soát dữ liệu, dọn kho, an toàn khóa
node tests/frontend_test.js         # 74 test giao diện (cần Node.js >= 18)
python -m tools.soat_du_lieu        # soát chất lượng kho thật; --nghiem-khac = chỉ báo lỗi, thoát mã 1
python -m tools.kiem_tra_kho        # kho phải gọn (số file PDF, dung lượng, kích thước JSON ngày)
```

Ba lớp kiểm thử này chạy tự động trên **mọi pull request** qua workflow `ci.yml` — nhờ vậy ba loại lỗi
từng xảy ra (test giao diện vỡ âm thầm, bản tin thiếu bản dịch, hex lọt ra ngoài design tokens) không
thể lọt vào `main` nữa.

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

Ngưỡng `chua_dich` cố ý bỏ qua tên riêng/địa danh có dấu (`Flávio`, `Phú Quý`, `Long Thành`) — đo
trên kho thật, tỷ lệ dấu cao nhất ở những câu đã dịch đúng là 4%.

* `tests/test_pdf_report.py` — mô hình dữ liệu đa ngữ, tách nội dung vi/en, không in chuỗi lỗi API,
  thoát HTML, URL không hợp lệ, PDF hợp lệ (magic bytes), dấu tiếng Việt, nội dung tiếng Anh,
  link bấm được, báo cáo 300 tin, tên file duy nhất, dữ liệu thật trong repo.
* `tests/test_archive.py` — gộp tin giữa 2 phiên không mất tin, chống trùng link, lưu 3 PDF theo
  ngôn ngữ, `index.json` (`pdfs` cũ + `reports` mới), công cụ xuất bù.
* `tests/test_pipeline.py` — chạy `dang_ban_tin()` với AI/mạng/Drive/email được giả lập: đủ 3 PDF và
  `index.json`; lỗi một ngôn ngữ không mất ngôn ngữ khác; lỗi lưu PDF không phá dữ liệu; lỗi Drive
  không chặn xuất bản; dịch chỉ dịch phần thiếu, lỗi API không làm hỏng kho; không hardcode khóa.
* `tests/frontend_test.js` — HTML có khối tải 3 ngôn ngữ, hàm `pdfCho()` chọn đúng file (kể cả lùi về
  dữ liệu cũ), nhãn đổi theo ngôn ngữ, không có `javascript:` trong link; thêm bộ kiểm thử vòng 13:
  quy mô đầu trang, thẻ tin + tiêu đề đồng nhất 19 px, hover 200 ms, tiêu đề chuyên mục 25 px + kẻ 2 px,
  `khuVucSection()` / `demKhuVuc()` / `regionHref()` / `regionSwitch()`, đồng bộ bộ lọc khu vực,
  `ed_counts` khớp dữ liệu thật, nhãn S/C ↔ M/A và màu token.

Kiểm thử **không** gọi Gemini, không gọi mạng, không gửi email, không tiêu tốn credit API.

### Bản tiếng Anh thiếu tóm tắt thì hiển thị thế nào?
Tin quốc tế lấy từ AP, BBC, Politico… vốn đã có tiêu đề tiếng Anh; tiêu đề đó được ghi thẳng vào
`title_en` (`translate_en.py`, hoặc `python tools/backfill_title_en.py` cho kho cũ — chỉ chép nguyên
văn, không gọi AI). Nếu một tin **chưa có `summary_en`**, trang bản tiếng Anh hiển thị dòng ghi chú
*“The English summary for this story is not ready yet…”* cùng nhãn *Not translated* — **không** hiển thị
câu tóm tắt tiếng Việt thay thế. Workflow **Dich bu tieng Anh cho tin cu** (`dich_bu_tieng_anh.yml`) sẽ dịch bù; chạy tay workflow
này sau khi đổi mật độ tin để kho tiếng Anh đuổi kịp.

**Vì sao tin lại bị bỏ sót?** Bản dịch được xử lý theo lô 25 tin/lần gọi Gemini (`translate_en.py`).
Một lô lỗi (hết hạn mức, mạng, JSON hỏng, hoặc model trả thiếu id) bị bỏ qua toàn bộ; nếu hai lô liên
tiếp lỗi thì bước dịch dừng ngay. Tin trong các lô đó không được dọn dẹp gì thêm, trong khi lần chạy
hôm sau lại xếp ngày MỚI lên trước — nên tin cũ có thể nằm chờ rất lâu. Ba thay đổi để hết hẳn:
1. "Đã dịch" chỉ tính khi bản dịch **có chữ và không phải tiếng Việt**; bản dịch rỗng / bản dịch hỏng
   bị xoá và dịch lại (trước đây chỉ cần key tồn tại là bị coi là xong, mãi mãi).
2. Cuối mỗi lần chạy, ngày còn thiếu bản dịch được ghi vào `docs/data/_cho_dich.json`; lần chạy sau
   (kể cả workflow hằng ngày) xử lý các ngày đó **trước**, xếp từ cũ đến mới.
3. Tệp `_cho_dich.json` không khớp mẫu `YYYY-MM-DD.json` nên không bị trang web coi là một ngày dữ liệu.

### Bảo trì kho (`tools/don_kho.py`)

Kho để ở Git nên phải có ngưỡng, nếu không repo phình mãi:

```bash
python -m tools.don_kho --xem-truoc                       # xem sẽ làm gì, không ghi
python -m tools.don_kho --khu-trung-tin --ca-muc          # gộp tin trùng (mặc định chỉ trong 1 mục)
python -m tools.don_kho --don-pdf --giu-ngay 60           # giữ PDF 60 ngày gần nhất
```

* **Gộp tin trùng**: cùng tiêu đề (đã bỏ dấu, bỏ đuôi kiểu ` - VnExpress`) hoặc cùng link sau khi
  chuẩn hoá, **và** tóm tắt không mâu thuẫn. Bản của phiên sớm hơn được giữ, chỗ trống (giờ, bản
  dịch) được bổ sung từ bản sao. Hai tin cùng tiêu đề nhưng tóm tắt khác hẳn thì giữ cả hai.
* **Dọn PDF**: file cũ hơn 60 ngày bị xoá khỏi Git và ghi sổ vào `docs/data/_pdf_luu_tru.json`.
  Dữ liệu bản tin trong `docs/data` **không bị xoá** — cần lại PDF cũ thì chạy `xuat_bu_pdf.yml`
  để dựng lại từ dữ liệu. Nhờ vậy mỗi lần deploy không còn upload gần 100 MB.
* `tools/kiem_tra_kho.py` chặn trên CI khi vượt 700 file PDF / 120 MB / 400 KB mỗi ngày.

### Kho lạnh PDF — PDF cũ vẫn tải được (`tools/kho_lanh.py`)

Dọn PDF khỏi Git **không có nghĩa là độc giả mất báo cáo cũ**. Trước khi xoá, PDF được đưa lên
**GitHub Release** theo tháng (`pdf-YYYY-MM`):

```bash
python -m tools.khoi_phuc_pdf              # lấy lại PDF đã dọn TỪ LỊCH SỬ GIT (bản gốc, không dựng lại)
python -m tools.kho_lanh --luu-tru         # đóng gói theo tháng + upload Release + ghi sổ
python -m tools.kho_lanh --kiem-tra-link   # kiểm chứng mọi URL trong sổ đều có asset thật
python -m tools.kho_lanh --nap-lai         # tải toàn bộ PDF đã lưu trữ về docs/pdf
```

* Sổ `docs/data/_pdf_luu_tru.json` ghi: tháng nào, ngày nào, tên file nào, URL tải.
* Trang web nạp sổ này và **hiện nút `Lưu trữ` thay cho “Chưa có bản PDF”** → bấm là tải được báo
  cáo của ngày cũ, mở trên GitHub.
* `tools/khoi_phuc_pdf.py` lấy lại đúng **bản gốc** đã phát hành từ lịch sử Git (không dựng lại),
  dùng `git log --diff-filter=D` + `git show <commit>^:<path>`.
* Thứ tự trong `don_kho.yml` được sắp để **lưu trữ trước, xoá sau** — không bao giờ có ngày nào
  mất PDF mà chưa có bản lưu trữ, và bước `--kiem-tra-link` chặn workflow nếu link không sống.

---

## 5b. Nguồn tin UAE (Gulf News, Khaleej Times) và chống trùng lặp

* Khai báo trong `config/news_sources.yaml` (`uae_gulf_news`, `uae_khaleej_times`); bộ đọc ở `uae_sources.py`; chống trùng ở `dedup.py`.
* **Chỉ lưu siêu dữ liệu**: tiêu đề, mô tả ngắn (≤ 300 ký tự), tác giả, giờ đăng, tên báo và link về bài gốc. Không lưu toàn văn.
* Chống trùng 3 tầng: trong một lần thu thập (cùng id / URL đã bỏ tham số theo dõi / tiêu đề gần giống), so với 14 ngày đã lưu, và bỏ bài đăng quá 48 giờ. Tin bị bỏ nằm trong `docs/data/_loai/<ngày>.json` kèm lý do.
* Lọc theo tín hiệu đầu tư trước khi gọi Gemini (`filter_policy: keep_only`, cấu hình ở `config/editorial_filter.yaml`).
* **Tắt khẩn cấp** không cần sửa code: đặt biến `NEWS_SOURCES_DISABLED=uae_gulf_news,uae_khaleej_times` (hoặc `enabled: false` trong YAML).
* Đây là API nội bộ của website, **không có tài liệu chính thức** và điều khoản của Gulf News hạn chế sao chép/dùng thương mại — đọc ghi chú `note` của từng nguồn trước khi dùng cho mục đích thương mại.
* Kiểm tra trên máy có mạng: `python -m tools.kiem_tra_nguon --mo-link` (chỉ đọc; báo HTTP status, tỷ lệ trường, robots.txt).

## 6. Tự động hoá (GitHub Actions)

| Workflow | Kích hoạt | Việc làm |
|---|---|---|
| `daily_news.yml` | `workflow_dispatch` (nút Run workflow / cron-job.org) **và lịch dự phòng trong repo 07:50 & 16:20 giờ VN** (chỉ chạy khi phiên đó chưa có bản tin, xem `tools/da_chay_phien.py`) | Cài đặt → **chạy kiểm thử** → `--build` → `--publish` (3 PDF, kho, email nếu bật) → commit `docs/` → deploy Pages |
| `dich_bu_tieng_anh.yml` | Chạy tay | Dịch bù số lớn tin cũ (`dich_bu.py`) → commit `docs/data` → deploy Pages |
| `xuat_bu_pdf.yml` | Chạy tay | Xuất bù PDF tiếng Anh / song ngữ cho khoảng ngày → commit `docs/` → deploy Pages |
| `ci.yml` | Mọi pull request + push lên `main` | Chạy 74 test giao diện + 99 test Python + soát kho thật + kiểm tra "kho gọn". **Không** gọi AI, không cần secret. |
| `don_kho.yml` | Theo lịch (thứ Hai 03:00 UTC) + chạy tay | **Lưu trữ PDF cũ lên Release trước**, rồi mới dọn khỏi Git (giữ 60 ngày trong `docs/pdf`); gộp tin trùng nội dung. Chạy `pytest` + soát kho + kiểm chứng link trước khi commit. |
| `kho_lanh.yml` | Chạy tay | Đưa PDF cũ lên GitHub Release theo tháng, ghi sổ `_pdf_luu_tru.json`, kiểm chứng link. Dùng khi cần lưu trữ bù hoặc dựng lại kho lạnh. |
| `canh_bao_that_bai.yml` | Khi một trong các workflow trên kết thúc | Tự mở Issue (nhãn `canh-bao-tu-dong`) kèm log + cách xử lý khi workflow đỏ; **tự đóng** khi chạy thành công trở lại. |

Quy tắc chịu lỗi: một nguồn tin lỗi, một lần gọi Gemini lỗi, một ngôn ngữ PDF lỗi, Drive lỗi hay
email lỗi **chỉ được ghi log** — PDF đã tạo và dữ liệu đã lưu vẫn nguyên vẹn (riêng lỗi ghi kho dữ liệu
thì job báo đỏ, vì mọi bước sau đều dựa trên kho).

---

## 7. Cấu hình (biến môi trường / GitHub Secrets)

| Tên | Bắt buộc | Dùng cho |
|---|---|---|
| `GEMINI_API_KEY` | ✅ | Tóm tắt AI + dịch tiếng Anh |
| `MEDIA_STACK_API_KEY` | ⬜ | Nguồn tin Mediastack (thiếu thì bỏ qua nguồn này) |
| `ENABLE_EMAIL` | ⬜ | `"true"` để bật gửi email (mặc định tắt) |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `RECIPIENT_EMAILS` | ⬜ | Gửi email (Bcc) kèm PDF |
| `GDRIVE_SERVICE_ACCOUNT_JSON`, `GDRIVE_FOLDER_ID` | ⬜ | Upload PDF lên Google Drive |
| `PHIEN` | ⬜ | Ép phiên `sang` / `chieu` khi chạy thử |

Không có khóa/ mật khẩu nào nằm trong mã nguồn; mọi giá trị nhạy cảm đọc từ biến môi trường
và không được in ra log.

---

## 8. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Bản tiếng Anh thiếu tin | Tin chưa được dịch (`translate_en.py` chưa chạy tới hoặc hết hạn mức Gemini) | Xem số "bỏ qua" ở bìa PDF; chạy workflow “Dich bu tieng Anh” hoặc `python dich_bu.py`, rồi `python main.py --only-pdf --date YYYY-MM-DD --lang en` |
| Log báo "WeasyPrint không dùng được" | Máy thiếu `libpango` | Không sao: đã tự dùng ReportLab. Muốn dùng WeasyPrint thì cài `libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0` |
| Nút tải báo "Chưa có cho ngày này" | Ngày đó chưa có PDF cho ngôn ngữ tương ứng | Chạy `python tools/backfill_pdfs.py --from <ngày>` (không gọi AI) |
| PDF trống | Ngày đó chưa có tin, hoặc tất cả tin đều thiếu bản dịch (bản `en`) | Kiểm tra `docs/data/<ngày>.json`; xem số tin bị bỏ trong log |
| Trang web không thấy ngày mới | `index.json` chưa cập nhật | `python archive.py --rebuild-index` |
| Gemini liên tục lỗi 429 | Hết hạn mức | Hệ thống đã có ngân sách chờ + thử lại; tin lỗi được lưu và tự tóm tắt lại ở lần chạy sau |

---

## 9. Yêu cầu hệ thống

* Python 3.8+ (khuyến nghị 3.11), Node.js ≥ 18 (chỉ để chạy kiểm thử giao diện).
* API key Gemini ([Google AI Studio](https://aistudio.google.com/api-keys)); tùy chọn MediaStack.
* Cấu hình SMTP Gmail (App Password) nếu dùng email.

Chi tiết cài đặt từng bước (tạo repo, App Password, Service Account, Secrets): xem
[`HUONG_DAN_CAI_DAT.md`](HUONG_DAN_CAI_DAT.md).
