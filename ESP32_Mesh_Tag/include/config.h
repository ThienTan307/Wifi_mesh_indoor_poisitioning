#pragma once
#define MESH_PREFIX   "ESP_MESH_IPS"
#define MESH_PASSWORD "mesh_pass_2025"
#define MESH_PORT     5555


#define TAG_ID  "TAG_01"


#define SCAN_INTERVAL_MIN_MS  100
#define SCAN_INTERVAL_MAX_MS  200


//#define EMA_ALPHA  0.8f


#define NUM_TARGET_BSSIDS  4

// Placeholder BSSIDs - THAY THE bang BSSID thuc te truoc khi nap firmware
static const char* const TARGET_BSSIDS[NUM_TARGET_BSSIDS] = {
    //"14:63:93:8C:FA:6D",   // AP_01 
    "20:50:0D:E3:E6:31",   // AP_02
    "70:4B:CA:5D:DC:E9",   // AP_04 
    "58:2A:BD:D3:57:E1",   // AP_05 
    "3C:8A:1F:D4:A0:DD"    // AP6
};