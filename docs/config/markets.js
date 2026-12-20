{
  "version": 1,
  "_note": "Danh sách thị trường của trang. Thêm thị trường mới = thêm một khối vào 'markets' + cờ SVG + ảnh nền (xem HUONG_DAN_THI_TRUONG.md). Chuyên mục không thuộc thị trường nào (quoc-te, mediastack) là tin toàn cầu dùng chung; hiển thị ở mọi thị trường có show_global=true. / Market registry: add a block, a flag SVG and a background image to add a market.",
  "default": "uae",
  "markets": [
    {
      "id": "uae",
      "order": 10,
      "label": { "en": "UAE", "vi": "UAE" },
      "name": { "en": "United Arab Emirates", "vi": "Các Tiểu vương quốc Ả Rập Thống nhất" },
      "flag": "assets/flags/ae.svg",
      "accent": "#C8A24A",
      "legacy_region": "intl",
      "show_global": true,
      "sections": ["uae-news"],
      "background": {
        "image": "assets/backgrounds/uae.jpg",
        "image_mobile": "assets/backgrounds/uae-m.jpg",
        "position": "center 30%",
        "scrim": 0.6,
        "fallback": ["#0B2B45", "#C9A66B"],
        "credit": null
      }
    },
    {
      "id": "vn",
      "order": 20,
      "label": { "en": "Vietnam", "vi": "Việt Nam" },
      "name": { "en": "Vietnam", "vi": "Việt Nam" },
      "flag": "assets/flags/vn.svg",
      "accent": "#DA251D",
      "legacy_region": "dom",
      "show_global": true,
      "sections": ["trong-nuoc", "cafef", "cafebiz"],
      "background": {
        "image": "assets/backgrounds/vietnam.jpg",
        "image_mobile": "assets/backgrounds/vietnam-m.jpg",
        "position": "center 40%",
        "scrim": 0.6,
        "fallback": ["#14304F", "#B8352E"],
        "credit": null
      }
    }
  ]
}
