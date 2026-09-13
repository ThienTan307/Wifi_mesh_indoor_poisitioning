#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <vector>

struct RssiEntry {
    String bssid;   
    int    rssi;    
    bool   found;  
};

enum class ScanState : uint8_t {
    IDLE        = 0,  // Chua bat dau scan
    SCANNING    = 1,  // Dang doi scan ket thuc (async)
    RESULT_READY = 2, // Scan xong, co the doc ket qua
};

class WifiScanner {
public:
    void init();

    bool startScan();

    bool isResultReady() const;

    bool isIdle() const;

    std::vector<RssiEntry> collectResults(const char* const* targetBssids, uint8_t count);
    void resetForNextScan();

    const char* stateStr() const;

private:
    ScanState _state = ScanState::IDLE;
    unsigned long _retryAfter = 0;

    // Chuan hoa BSSID: lowercase + trim
    static String normalizeBssid(const String& raw);
};