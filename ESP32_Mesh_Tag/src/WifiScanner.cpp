#include "WifiScanner.h"

void WifiScanner::init() {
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
        return false;
    }
    if (millis() < _retryAfter) {
        return false;
    }

   
    int result = WiFi.scanNetworks(true, false, false,200, 1);

    if (result == WIFI_SCAN_RUNNING) {
        _state = ScanState::SCANNING;
        return true;
    }

    if (result >= 0) {
        _state = ScanState::RESULT_READY;
        return true;
    }

    _retryAfter = millis() + 500;
    return false;
}

bool WifiScanner::isResultReady() const {
    if (_state == ScanState::RESULT_READY) {
        return true;
    }
    if (_state == ScanState::SCANNING) {
        int n = WiFi.scanComplete();
        if (n >= 0) {
            const_cast<WifiScanner*>(this)->_state = ScanState::RESULT_READY;
            return true;
        }
        
        if (n == WIFI_SCAN_FAILED) {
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

    std::vector<RssiEntry> results(count);
    for (uint8_t i = 0; i < count; i++) {
        results[i].bssid = normalizeBssid(String(targetBssids[i]));
        results[i].rssi  = -100;  
        results[i].found = false;
    }

    int numScanned = WiFi.scanComplete();

    if (numScanned <= 0) {
        WiFi.scanDelete();
        _state = ScanState::IDLE;
        return results;
    }

    for (int i = 0; i < numScanned; i++) {
        String scannedBssid = normalizeBssid(WiFi.BSSIDstr(i));
        for (uint8_t j = 0; j < count; j++) {
            if (scannedBssid == results[j].bssid) {
                results[j].rssi  = WiFi.RSSI(i);
                results[j].found = true;
                break;  
            }
        }
    }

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