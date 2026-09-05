#pragma once
// ============================================================
// EMA_filter.h - Bo loc Exponential Moving Average cho RSSI
// Muc dich: Khu nhieu RSSI thu tu moi truong RF
// ============================================================
#include <Arduino.h>
#include <map>

class EMAFilter {
public:
    /**
     * @param alpha He so lam muot: 0 < alpha <= 1
     *   alpha gan 0 = lam muot nhieu (cham phan ung)
     *   alpha gan 1 = phan ung nhanh (it lam muot)
     */
    explicit EMAFilter(float alpha = 0.3f);

    /**
     * @brief Cap nhat va lay RSSI da loc cho mot BSSID
     * @param bssid Dia chi MAC chuoi (khong phan biet hoa/thuong)
     * @param rssi  Gia tri RSSI moi nhat (dBm)
     * @return      Gia tri RSSI sau loc EMA
     */
    float update(const String& bssid, int rssi);

    /** Xoa toan bo trang thai loc (dung khi reset) */
    void reset();

private:
    float                   _alpha;   // He so EMA
    std::map<String, float> _state;   // BSSID -> EMA hien tai
};
