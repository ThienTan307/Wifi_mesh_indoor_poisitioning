// ============================================================
// EMA_filter.cpp - Cai dat bo loc EMA
// Cong thuc: EMA_n = alpha * x_n + (1 - alpha) * EMA_(n-1)
// ============================================================
#include "EMA_filter.h"

EMAFilter::EMAFilter(float alpha) : _alpha(alpha) {}

float EMAFilter::update(const String& bssid, int rssi) {
    auto it = _state.find(bssid);
    if (it == _state.end()) {
        // Lan dau gap BSSID: khoi tao bang chinh gia tri do duoc
        _state[bssid] = static_cast<float>(rssi);
    } else {
        // Ap dung cong thuc EMA
        it->second = _alpha * static_cast<float>(rssi)
                   + (1.0f - _alpha) * it->second;
    }
    return _state[bssid];
}

void EMAFilter::reset() {
    // Xoa STL map - khong de lai memory leak
    _state.clear();
}
