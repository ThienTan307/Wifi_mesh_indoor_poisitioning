#pragma once

#include <Arduino.h>
#include <map>

class EMAFilter {
public:
    explicit EMAFilter(float alpha ); 
    //khong gan gia tri mac dinh cho alpha, de tranh truong hop nguoi dung quen truyen tham so
    float update(const String& bssid, int rssi);
    void reset();

private:
    float                   _alpha;   
    std::map<String, float> _state;   
};
//done