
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
    if (millis() < _retryAfter) {
        return false;
    }

    // AP muc tieu co the nam khac kenh mesh, nen quet tat ca kenh 2.4 GHz.
    int result = WiFi.scanNetworks(true, false, false, 200, 0);

    if (result == WIFI_SCAN_RUNNING) {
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
    _retryAfter = millis() + 500;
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
            const_cast<WifiScanner*>(this)->_retryAfter = millis() + 500;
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