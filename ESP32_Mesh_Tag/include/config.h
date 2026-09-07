#pragma once
// ============================================================
// config.h - ESP32_Mesh_Tag
// Cau hinh toan bo he thong Mesh - PHAI dong bo voi AP va Gateway
// ============================================================

// ---- Thong so mang Mesh (GIONG HET NHAU tren ca 3 node) ----
#define MESH_PREFIX   "ESP_MESH_IPS"
#define MESH_PASSWORD "mesh_pass_2025"
#define MESH_PORT     5555

// ---- Nhan dang Tag nay ------------------------------------
// Moi Tag phai co TAG_ID khac nhau neu co nhieu Tag trong he thong
#define TAG_ID  "TAG_01"

// [FIX] TỐI ƯU HÓA REALTIME CỰC ĐẠI
// Giảm interval xuống mức thấp nhất an toàn cho mesh (100-200ms).
// Bản thân việc scan đã tốn khoảng 800ms, nên tổng thời gian cycle = ~900-1000ms.
// => Đảm bảo Tag gửi data về Gateway với tần suất xấp xỉ 1 lần/giây!
#define SCAN_INTERVAL_MIN_MS  100
#define SCAN_INTERVAL_MAX_MS  200

// ---- He so EMA (Exponential Moving Average) ---------------
// [FIX] Để realtime, hệ thống không nên bị giữ lại bởi kết quả cũ quá lâu.
// alpha = 0.8: Lấy 80% kết quả vừa quét được + 20% kết quả cũ.
// Điều này giúp tín hiệu được lọc nhiễu nhẹ, nhưng lập tức bắt kịp 
// nếu Tag thật sự di chuyển sang phòng khác.
#define EMA_ALPHA  0.8f

// ---- Danh sach BSSID muc tieu (Anchor AP) -----------------
// QUAN TRONG: Dien BSSID thuc te cua 5 ESP32_Mesh_AP vao day
// Dinh dang: "xx:xx:xx:xx:xx:xx" (lowercase, co dau ':')
// Cac AP nay la Access Point cua mang Wi-Fi ngoai (mang Station),
// khong phai la Mesh Node ID. Lay tu: WiFi.BSSIDstr() khi AP dang chay.
#define NUM_TARGET_BSSIDS  6

// Placeholder BSSIDs - THAY THE bang BSSID thuc te truoc khi nap firmware
static const char* const TARGET_BSSIDS[NUM_TARGET_BSSIDS] = {
    "14:63:93:8C:FA:6D",   // AP_01 - Thay BSSID thuc te
    "64:66:B3:5E:CF:E0",   // AP_02 - Thay BSSID thuc te
    "FC:7C:02:9F:D0:0B",   // AP_03 - Thay BSSID thuc te
    "70:4B:CA:5D:DC:E9",   // AP_04 - Thay BSSID thuc te
    "58:2A:BD:D3:57:E1",   // AP_05 - Thay BSSID thuc te
    "3C:8A:1F:D4:A0:DD"    //
};