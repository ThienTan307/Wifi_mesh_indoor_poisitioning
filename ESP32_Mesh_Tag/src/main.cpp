#include <Arduino.h>
#include <painlessMesh.h>
#include <ArduinoJson.h>

#include "config.h"
#include "EMA_filter.h"
#include "WifiScanner.h"


Scheduler     userScheduler;  
painlessMesh  mesh;
EMAFilter     emaFilter(EMA_ALPHA);
WifiScanner   scanner;


unsigned long lastSendTime   = 0;  
unsigned long scanIntervalMs = SCAN_INTERVAL_MIN_MS;
unsigned long nextScanAttemptTime = 0;
unsigned long scanStartTime  = 0;


void processAndSend();
void meshOnReceive(uint32_t from, String& msg);
void meshOnNewConnection(uint32_t nodeId);
void meshOnChangedConnections();

// ============================================================
// SETUP
// ============================================================
void setup() {
    Serial.begin(115200);
    delay(200);

    mesh.setDebugMsgTypes(ERROR | STARTUP);
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &userScheduler, MESH_PORT, WIFI_AP_STA);
    
    mesh.onReceive(&meshOnReceive);
    mesh.onNewConnection(&meshOnNewConnection);
    mesh.onChangedConnections(&meshOnChangedConnections);

    scanner.init();

    Serial.printf("[TAG] Node ID: %u | TAG_ID: %s\n", mesh.getNodeId(), TAG_ID);
    Serial.printf("[TAG] Mesh PREFIX: %s | PORT: %d\n", MESH_PREFIX, MESH_PORT);
    Serial.printf("[TAG] Scan interval: %d-%dms | EMA alpha: %.2f\n",
                  SCAN_INTERVAL_MIN_MS, SCAN_INTERVAL_MAX_MS, EMA_ALPHA);
    Serial.printf("[TAG] Theo doi %d BSSIDs muc tieu (ASYNC scan mode)\n", NUM_TARGET_BSSIDS);
}

// ============================================================
// LOOP 
// ============================================================
void loop() {
    mesh.update();

    unsigned long now = millis();

    // PHA 1: Bat dau scan moi
    if (scanner.isIdle() &&
        (now - lastSendTime >= scanIntervalMs) &&
        (now >= nextScanAttemptTime)) {
        scanStartTime = now;
        bool started = scanner.startScan();
        if (started) {
            Serial.printf("[TAG] Bat dau async scan lan %u...\n", millis());
        } else {
            nextScanAttemptTime = now + 500;
        }
    }

    // PHA 2 & 3: Scan xong -> xu ly -> reset
    if (scanner.isResultReady()) {
        processAndSend();
        scanner.resetForNextScan();
        lastSendTime = millis();
        scanIntervalMs = random(SCAN_INTERVAL_MIN_MS, SCAN_INTERVAL_MAX_MS + 1);
    }
}

// ============================================================
// HAM XU LY CHINH
// ============================================================
void processAndSend() {
    unsigned long now = millis();
    unsigned long scanDuration = now - scanStartTime;

    // --- Buoc 1: Doc ket qua scan tu scanner ---
    std::vector<RssiEntry> rawResults =
        scanner.collectResults(TARGET_BSSIDS, NUM_TARGET_BSSIDS);

    // --- Buoc 2: Ap dung bo loc EMA len tung BSSID ---
    float emaValues[NUM_TARGET_BSSIDS];
    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        if (rawResults[i].found) {
            // Chỉ cập nhật EMA khi thật sự tìm thấy sóng
            emaValues[i] = emaFilter.update(rawResults[i].bssid, rawResults[i].rssi);
        } else {
            // [ĐÃ SỬA] TUYỆT ĐỐI KHÔNG đưa -100 vào hàm update() làm hỏng bộ lọc!
            // Chỉ gán trực tiếp -100 để báo cho PC biết là mất tín hiệu.
            emaValues[i] = -100.0f;
        }
    }

    
    
    JsonDocument doc;
    doc["tag_id"] = TAG_ID;
    JsonObject rssiMap = doc["rssi"].to<JsonObject>();
    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        rssiMap[TARGET_BSSIDS[i]] = round(emaValues[i] * 10.0f) / 10.0f;
    }



    String payload;
    payload.reserve(256);
    serializeJson(doc, payload);

   
    bool ok = mesh.sendBroadcast(payload);

    Serial.println(payload);
    Serial.printf("[TAG] Broadcast %s (%d bytes) -> %s | scan=%lums\n",
                  TAG_ID, payload.length(), ok ? "OK" : "FAIL", scanDuration);

    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        Serial.printf("  [%s] raw=%ddBm ema=%.1fdBm %s\n",
                      rawResults[i].bssid.c_str(),
                      rawResults[i].found ? rawResults[i].rssi : -999,
                      emaValues[i],
                      rawResults[i].found ? "" : "(NOT FOUND)");
    }
}


void meshOnReceive(uint32_t from, String& msg) {
    Serial.printf("[TAG] Received from %u: %s\n", from, msg.c_str());
}

void meshOnNewConnection(uint32_t nodeId) {
    Serial.printf("[TAG] New connection: nodeId=%u | Total nodes: %u\n",
                  nodeId, mesh.getNodeList().size() + 1);
}

void meshOnChangedConnections() {
    Serial.printf("[TAG] Mesh topology changed. Nodes: %u\n",
                  mesh.getNodeList().size() + 1);
}