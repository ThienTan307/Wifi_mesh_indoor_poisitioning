// ============================================================
// WifiScanner.cpp - Quet Wi-Fi theo danh sach BSSID muc tieu
//
// [FIX] Async Scan Implementation:
//   Truoc (BLOCKING - BUG):
//     WiFi.scanNetworks(async=false) -> block 1.5-2.5s
//     -> mesh.update() khong duoc goi -> mesh timeout -> packet loss
//     -> ESP32 tra ve RSSI cached cu -> RSSI dong bang
//
//   Sau (ASYNC - FIX):
//     WiFi.scanNetworks(async=true) -> tra ve ngay, scan chay nen
//     -> loop() tiep tuc goi mesh.update() binh thuong
//     -> Khi WiFi.scanComplete() >= 0: doc ket qua
//     -> RSSI that su cua moi truong hien tai
// ============================================================
#include "WifiScanner.h"

void WifiScanner::init() {
    // Khong reset hoac doi mode Wi-Fi: painlessMesh can WIFI_AP_STA
    // de duy tri mesh trong khi Tag quet cac BSSID.
    // Delay ngan cho Wi-Fi stack on dinh sau khi mesh.init()
    delay(100);
    _state = ScanState::IDLE;
}

String WifiScanner::normalizeBssid(const String& raw) {
    String s = raw;
    s.toLowerCase();
    s.trim();
    return s;
}

bool WifiScanner::startScan() {
    if (_state != ScanState::IDLE) {
        // Dang scan hoac chua doc ket qua cu - khong bat dau scan moi
        return false;
    }

    // [KEY FIX CỰC KỲ QUAN TRỌNG] Ép xung tốc độ Scan lên 13 lần!
    // Mặc định WiFi.scanNetworks quét TẤT CẢ 13 kênh (tốn 1.5 - 2 giây).
    // Vì tất cả ESP32 trong mạng painlessMesh ĐỀU NẰM CHUNG 1 KÊNH,
    // Tag chỉ cần quét đúng kênh hiện tại của nó.
    uint8_t mesh_channel = WiFi.channel();
    if (mesh_channel == 0) mesh_channel = 1; // Fallback an toàn

    // async=true, show_hidden=false, passive=false, max_ms_per_chan=80ms, channel=mesh_channel
    // Chỉ quét 1 kênh tốn 80ms! Tổng cycle time giờ chỉ còn ~180ms.
    int result = WiFi.scanNetworks(true, false, false, 80, mesh_channel);

    if (result == WIFI_SCAN_RUNNING || result == WIFI_SCAN_FAILED) {
        // WIFI_SCAN_RUNNING (-1) = da bat dau async scan thanh cong
        _state = ScanState::SCANNING;
        return true;
    }

    // Ket qua tuc thi (hiem gap) - scan xong ngay
    if (result >= 0) {
        _state = ScanState::RESULT_READY;
        return true;
    }

    // Loi bat ngo
    return false;
}

bool WifiScanner::isResultReady() const {
    if (_state == ScanState::RESULT_READY) {
        return true;
    }
    if (_state == ScanState::SCANNING) {
        // Kiem tra scan da hoan thanh chua.
        // WiFi.scanComplete() tra ve:
        //   >= 0 : So luong AP tim thay (scan xong)
        //   WIFI_SCAN_RUNNING (-1): Dang scan
        //   WIFI_SCAN_FAILED  (-2): Loi
        int n = WiFi.scanComplete();
        if (n >= 0) {
            // Scan xong! Chuyen state (const_cast vi ham la const)
            const_cast<WifiScanner*>(this)->_state = ScanState::RESULT_READY;
            return true;
        }
        // Van dang scan hoac loi
        if (n == WIFI_SCAN_FAILED) {
            // Scan that bai, reset de thu lai
            const_cast<WifiScanner*>(this)->_state = ScanState::IDLE;
            WiFi.scanDelete();
        }
    }
    return false;
}

bool WifiScanner::isIdle() const {
    return _state == ScanState::IDLE;
}

std::vector<RssiEntry> WifiScanner::collectResults(
        const char* const* targetBssids, uint8_t count) {

    // Khoi tao ket qua mac dinh: khong tim thay
    std::vector<RssiEntry> results(count);
    for (uint8_t i = 0; i < count; i++) {
        results[i].bssid = normalizeBssid(String(targetBssids[i]));
        results[i].rssi  = -100;  // Gia tri "khong co tin hieu"
        results[i].found = false;
    }

    // Lay so luong AP tim thay tu ket qua async scan
    int numScanned = WiFi.scanComplete();

    if (numScanned <= 0) {
        // Khong tim thay AP nao hoac scan that bai
        WiFi.scanDelete();
        _state = ScanState::IDLE;
        return results;
    }

    // So khop ket qua scan voi danh sach BSSID muc tieu
    for (int i = 0; i < numScanned; i++) {
        String scannedBssid = normalizeBssid(WiFi.BSSIDstr(i));
        for (uint8_t j = 0; j < count; j++) {
            if (scannedBssid == results[j].bssid) {
                results[j].rssi  = WiFi.RSSI(i);
                results[j].found = true;
                break;  // Tim thay roi, kiem tra target tiep theo
            }
        }
    }

    // QUAN TRONG: Giai phong RAM buffer scan sau khi xu ly xong.
    // Neu khong goi, RAM se bi leak sau moi vong scan.
    WiFi.scanDelete();

    return results;
}

void WifiScanner::resetForNextScan() {
    _state = ScanState::IDLE;
}

const char* WifiScanner::stateStr() const {
    switch (_state) {
        case ScanState::IDLE:         return "IDLE";
        case ScanState::SCANNING:     return "SCANNING";
        case ScanState::RESULT_READY: return "RESULT_READY";
        default:                      return "UNKNOWN";
    }
}
