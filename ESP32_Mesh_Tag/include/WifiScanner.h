#pragma once
// ============================================================
// WifiScanner.h - Quet Wi-Fi theo danh sach BSSID muc tieu
//
// [FIX] Chuyen sang Async Scan de khong block painlessMesh:
//   - WiFi.scanNetworks(async=true): tra ve ngay, khong block
//   - Loop kiem tra WiFi.scanComplete() >= 0 de biet scan xong
//   - mesh.update() chay tu do trong loop(), khong bi gian doan
//
// Flow moi:
//   loop() {
//     mesh.update();              // Luon duoc goi
//     scanner.startScanIfReady(); // Bat dau scan (neu chua scan)
//     if (scanner.isResultReady()) {
//         results = scanner.collectResults();
//         // ... xu ly RSSI, gui payload ...
//         scanner.resetForNextScan();
//     }
//   }
// ============================================================
#include <Arduino.h>
#include <WiFi.h>
#include <vector>

// Cau truc du lieu cho 1 BSSID muc tieu
struct RssiEntry {
    String bssid;   // Dia chi MAC (lowercase, dinh dang aa:bb:cc:...)
    int    rssi;    // RSSI do duoc (dBm). -100 neu khong tim thay
    bool   found;   // true neu AP xuat hien trong lan quet nay
};

// Trang thai state machine cua async scanner
enum class ScanState : uint8_t {
    IDLE        = 0,  // Chua bat dau scan
    SCANNING    = 1,  // Dang doi scan ket thuc (async)
    RESULT_READY = 2, // Scan xong, co the doc ket qua
};

class WifiScanner {
public:
    /**
     * @brief Khoi tao Wi-Fi scanner.
     * Goi mot lan trong setup(). Khong thay doi Wi-Fi mode vi painlessMesh can WIFI_AP_STA.
     */
    void init();

    /**
     * @brief Bat dau mot lan scan Wi-Fi khong dong bo (async).
     * Goi ham nay roi tra ve ngay lap tuc - KHONG block.
     * Kiem tra isResultReady() sau do de biet khi nao co ket qua.
     * @return true neu bat dau scan thanh cong, false neu dang scan hoac loi.
     */
    bool startScan();

    /**
     * @brief Kiem tra ket qua scan co san hay chua.
     * @return true neu scan da hoan thanh va chua duoc doc.
     */
    bool isResultReady() const;

    /**
     * @brief Kiem tra scanner dang o trang thai co the bat dau scan moi.
     */
    bool isIdle() const;

    /**
     * @brief Doc ket qua scan va so khop voi danh sach BSSID muc tieu.
     * PHAI goi sau khi isResultReady() tra ve true.
     * Tu dong giai phong RAM buffer scan (WiFi.scanDelete()).
     * @param targetBssids Mang con tro const char* chua cac BSSID can theo doi
     * @param count        So phan tu trong mang
     * @return             Vector<RssiEntry> - moi phan tu la 1 BSSID muc tieu
     */
    std::vector<RssiEntry> collectResults(const char* const* targetBssids, uint8_t count);

    /**
     * @brief Dat lai state ve IDLE de san sang cho vong scan tiep theo.
     * Goi sau khi da xu ly xong collectResults().
     */
    void resetForNextScan();

    /**
     * @brief Lay ten trang thai hien tai (debug).
     */
    const char* stateStr() const;

private:
    ScanState _state = ScanState::IDLE;
    unsigned long _retryAfter = 0;

    // Chuan hoa BSSID: lowercase + trim
    static String normalizeBssid(const String& raw);
};