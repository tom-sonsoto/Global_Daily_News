# Hướng dẫn: thị trường, cờ và ảnh nền

Trang web có thanh **Thị trường** (UAE / Việt Nam) dưới header. Mỗi thị trường có: nút kèm quốc kỳ, các chuyên mục tin riêng, và ảnh nền riêng. Tất cả khai báo trong **một file**: `docs/config/markets.json`.

## 1. Upload ảnh nền cho UAE và Việt Nam

Ảnh để vào thư mục `docs/assets/backgrounds/` (thư mục này đã có sẵn file `README.md`). Tên file phải đúng như bảng:

| Tên file | Dùng cho | Kích thước gợi ý | Dung lượng |
|---|---|---|---|
| `uae.jpg` | UAE, máy tính | 1920×1080 | ≤ 300 KB |
| `uae-m.jpg` | UAE, điện thoại (tùy chọn) | 720×1280 | ≤ 150 KB |
| `vietnam.jpg` | Việt Nam, máy tính | 1920×1080 | ≤ 300 KB |
| `vietnam-m.jpg` | Việt Nam, điện thoại (tùy chọn) | 720×1280 | ≤ 150 KB |

**Cách upload trên GitHub:** mở repo → vào thư mục `docs/assets/backgrounds` → **Add file → Upload files** → kéo ảnh vào → **Commit changes**. Vercel tự triển khai lại sau vài chục giây.

**Chưa upload ảnh thì sao?** Trang tự hiện nền màu dự phòng (xanh – vàng cát cho UAE, xanh đậm – đỏ cho Việt Nam). Không có lỗi hiển thị.

**Chọn ảnh thế nào để chữ vẫn rõ:**
- Ngang (16:9), vùng trời/đường chân trời ở nửa trên; công trình nổi bật (Burj Khalifa; Landmark 81, Bitexco…) nên nằm lệch trái hoặc phải, vì **cột đọc tin ở giữa được phủ đậm hơn** và sẽ làm mờ phần giữa ảnh.
- Tránh ảnh có chữ, logo, hoặc chi tiết quá dày. Nén bằng công cụ như Squoosh (xuất JPG chất lượng ~70–75).
- Nếu ảnh quá sáng/tối hoặc chữ ngoài thẻ khó đọc, chỉnh `scrim` trong `markets.json` (0.3–0.95; số càng lớn ảnh càng mờ, chữ càng rõ; mặc định 0.6). Muốn dịch vị trí cắt ảnh, đổi `position` (ví dụ `"center 20%"`).

**Bản quyền ảnh (quan trọng):** tôi chưa kiểm tra giấy phép của bất kỳ ảnh nào — việc này thuộc về bạn. Chỉ dùng ảnh do công ty tự chụp/mua, hoặc ảnh có giấy phép cho phép dùng trên website của doanh nghiệp. Với ảnh cần ghi nguồn (ví dụ Creative Commons BY), điền trường `credit` của thị trường, trang sẽ hiện dòng "Ảnh nền: …" ở chân trang:

```json
"credit": { "text": "Tên tác giả / nguồn, giấy phép", "url": "https://liên-kết-tới-trang-ảnh" }
```

(Nếu ảnh không cần ghi nguồn thì để `"credit": null`.) Ảnh công trình kiến trúc có thể còn có quyền của tác giả ảnh hoặc quy định riêng; khi nghi ngờ hãy hỏi người cấp phép.

## 2. Thêm một thị trường mới (ví dụ Singapore)

Làm theo thứ tự — bước 1 là dữ liệu, các bước còn lại là giao diện:

1. **Nguồn tin + chuyên mục (phía dữ liệu).** Thị trường chỉ hiện khi có tin. Cần một chuyên mục mới trong `archive.py` (`CAC_MUC`, ví dụ `("sg-news", "Quốc tế", "Singapore top stories")`) và một nguồn tin được khai báo/thu thập (xem `config/news_sources.yaml`, `uae_sources.py`). Chỉ dùng nguồn có API/RSS thật, được phép sử dụng; không tạo nguồn giả.
2. **Cờ:** thêm `docs/assets/flags/sg.svg` (SVG đơn giản, < 20 KB, không chứa script). Có thể tự vẽ hoặc lấy từ bộ cờ có giấy phép rõ ràng (kiểm tra giấy phép trước khi dùng).
3. **Khai báo** thêm một khối vào mảng `markets` trong `docs/config/markets.json`:

```json
{
  "id": "sg",
  "order": 30,
  "label": { "en": "Singapore", "vi": "Singapore" },
  "name":  { "en": "Singapore",  "vi": "Singapore" },
  "flag": "assets/flags/sg.svg",
  "accent": "#EF3340",
  "show_global": true,
  "sections": ["sg-news"],
  "background": {
    "image": "assets/backgrounds/singapore.jpg",
    "image_mobile": "assets/backgrounds/singapore-m.jpg",
    "position": "center 40%",
    "scrim": 0.6,
    "fallback": ["#0B2B45", "#EF3340"],
    "credit": null
  }
}
```

4. **Ảnh nền:** upload `singapore.jpg` (và `singapore-m.jpg`) như mục 1.
5. **Nhãn chuyên mục trong bộ lọc "Nguồn tin":** hiện tại danh sách này còn nằm trong `docs/index.html` (khối `<select id="sec">` và các khóa `opt_<id>` trong hai bảng ngôn ngữ). Với chuyên mục mới, cần thêm một `<option value="sg-news">` và `opt_sg-news` (vi/en) tại đó. *(Đây là điểm còn thủ công; có thể tự động hóa ở bước sau.)*
6. **Test:** `python -m pytest tests/test_markets.py` tự kiểm tra id trùng, chuyên mục có thật, cờ, màu dự phòng, độ phủ.

`order` quyết định thứ tự nút; `default` ở đầu file là thị trường mở khi khách vào lần đầu; `show_global: false` ẩn tin vĩ mô toàn cầu dùng chung ở thị trường đó. Với nhiều thị trường, thanh nút tự cuộn ngang trên màn hình hẹp.

## 3. Những điều cần biết

- **Chuyên mục không thuộc thị trường nào** (hiện là *Global macro news* và *Mediastack*) coi là tin toàn cầu dùng chung, hiện ở cả hai thị trường dưới tin riêng. Muốn tách hẳn: đặt `"show_global": false`.
- **Số tin ở sidebar "Archive"** (ví dụ 130/ngày) vẫn là **tổng mọi thị trường**; số trên nút thị trường và trong phần đầu ngày là số của thị trường đang chọn. Đưa số theo thị trường vào `index.json` có thể làm ở bước sau.
- **Tìm kiếm** quét toàn bộ thị trường, không bị giới hạn bởi nút đang chọn.
- **Khi bản tin UAE chưa có tin** trong phiên đó, trang ghi rõ "chưa có tin riêng của UAE" rồi hiện tin vĩ mô chung, thay vì để trống.
- **Nếu không tải được `markets.json`**, trang hoạt động như trước: không thanh thị trường, không nền, hiện toàn bộ tin.
- **Điện thoại** dùng ảnh `*-m.jpg` nếu có; chế độ Tiết kiệm dữ liệu của trình duyệt sẽ bỏ ảnh và chỉ dùng màu dự phòng.
- Link cũ dạng `?r=dom` (Trong nước) và `?r=intl` (Quốc tế) vẫn mở được: chuyển sang Việt Nam và UAE tương ứng.
