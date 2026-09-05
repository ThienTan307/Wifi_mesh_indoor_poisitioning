// ============================================================
// ESP32_Mesh_Tag - main.cpp
// Chuc nang: Thu thap RSSI 5 BSSID muc tieu, loc EMA,
//            dong goi JSON, phat broadcast len mang Mesh.
//
// [FIX] Kien truc Async Scan:
//   Truoc (BUG): WiFi.scanNetworks(blocking) chiem 1.5-2.5s
//     -> mesh.update() khong chay duoc -> mesh timeout, packet loss
//     -> Wi-Fi stack cache RSSI cu -> RSSI dong bang, vi tri khong doi
//
//   Sau (FIX): Tach loop thanh 3 pha, mesh.update() LUON duoc goi:
//     Phase 1: Bat dau scan async (tra ve ngay, khong block)
//     Phase 2: Doi scan hoan thanh (mesh.update() chay tu do)
//     Phase 3: Doc ket qua, loc EMA, gui JSON, doi SCAN_INTERVAL
//
// Luong hoat dong:
//   setup() -> khoi tao Wi-Fi + painlessMesh
//   loop()  -> mesh.update() [LUON CHAY]
//              + state machine: startScan -> wait -> collect -> send
// ============================================================
#include <Arduino.h>
#include <painlessMesh.h>
#include <ArduinoJson.h>

#include "config.h"
#include "EMA_filter.h"
#include "WifiScanner.h"

// ---- Doi tuong he thong ------------------------------------
Scheduler     userScheduler;  // Scheduler cho painlessMesh Task
painlessMesh  mesh;
EMAFilter     emaFilter(EMA_ALPHA);
WifiScanner   scanner;

// ---- Bien trang thai state machine -------------------------
// Phase 0: IDLE -> bat dau scan sau scanIntervalMs
// Phase 1: SCANNING -> doi scan xong (mesh.update() chay tu do)
// Phase 2: RESULT_READY -> doc + xu ly + gui -> ve Phase 0

unsigned long lastSendTime   = 0;  // Thoi diem gui payload gan nhat
unsigned long scanIntervalMs = SCAN_INTERVAL_MIN_MS;

// Thoi diem bat dau scan (de tinh total cycle time cho debug)
unsigned long scanStartTime  = 0;

// ---- Prototype ham -----------------------------------------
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

    // -- painlessMesh debug: chi hien ERROR, tat INFO/DEBUG
    //    De tranh log rac tren Serial cua con Gateway
    mesh.setDebugMsgTypes(ERROR | STARTUP);

    // -- Khoi tao mesh
    //    WIFI_AP_STA: node vua lam AP (cho cac node khac ket noi)
    //                 vua lam STA (ket noi len AP cua node tren)
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &userScheduler, MESH_PORT, WIFI_AP_STA);

    // -- Dang ky callback
    mesh.onReceive(&meshOnReceive);
    mesh.onNewConnection(&meshOnNewConnection);
    mesh.onChangedConnections(&meshOnChangedConnections);

    // -- Khoi tao WifiScanner (async mode)
    scanner.init();

    Serial.printf("[TAG] Node ID: %u | TAG_ID: %s\n", mesh.getNodeId(), TAG_ID);
    Serial.printf("[TAG] Mesh PREFIX: %s | PORT: %d\n", MESH_PREFIX, MESH_PORT);
    Serial.printf("[TAG] Scan interval: %d-%dms | EMA alpha: %.2f\n",
                  SCAN_INTERVAL_MIN_MS, SCAN_INTERVAL_MAX_MS, EMA_ALPHA);
    Serial.printf("[TAG] Theo doi %d BSSIDs muc tieu (ASYNC scan mode)\n", NUM_TARGET_BSSIDS);
}

// ============================================================
// LOOP - State Machine 3 pha (KHONG BAO GIO BLOCK)
// ============================================================
void loop() {
    // *** QUAN TRONG: mesh.update() PHAI duoc goi lien tuc ***
    // Day la yeu cau cung cua painlessMesh. Neu bi delay hay block
    // > vai tram ms, mesh se mat ket noi va phai reconnect.
    mesh.update();

    unsigned long now = millis();

    // ----------------------------------------------------------
    // PHA 1: Bat dau scan moi sau scanIntervalMs ke tu lan gui cuoi
    // ----------------------------------------------------------
    if (scanner.isIdle() && (now - lastSendTime >= scanIntervalMs)) {
        scanStartTime = now;
        bool started = scanner.startScan();
        if (started) {
            Serial.printf("[TAG] Bat dau async scan lan %u...\n", millis());
        } else {
            // Hiem gap: Wi-Fi stack busy, thu lai sau 50ms
            Serial.println("[TAG] WARN: Khong the bat dau scan, thu lai...");
        }
    }

    // ----------------------------------------------------------
    // PHA 2: Doi scan hoan thanh (mesh.update() chay tu do o tren)
    // ----------------------------------------------------------
    // (Khong can code gi o day - isResultReady() tu kiem tra)

    // ----------------------------------------------------------
    // PHA 3: Scan xong -> doc ket qua -> loc EMA -> gui JSON
    // ----------------------------------------------------------
    if (scanner.isResultReady()) {
        processAndSend();

        // Dat lai state -> IDLE, chuan bi cho vong scan tiep theo
        scanner.resetForNextScan();

        // Luu thoi diem gui de tinh khoang cach vong tiep theo
        lastSendTime = millis();

        // Tao khoang thoi gian ngau nhien cho chu ky tiep theo
        // Tranh xung dot scan neu co nhieu Tag hoat dong cung luc
        scanIntervalMs = random(SCAN_INTERVAL_MIN_MS, SCAN_INTERVAL_MAX_MS + 1);
    }
}

// ============================================================
// HAM XU LY CHINH: Doc ket qua scan -> EMA -> JSON -> Broadcast
// ============================================================
void processAndSend() {
    unsigned long now = millis();
    unsigned long scanDuration = now - scanStartTime;

    // --- Buoc 1: Doc ket qua scan tu scanner (da hoan thanh async) ---
    std::vector<RssiEntry> rawResults =
        scanner.collectResults(TARGET_BSSIDS, NUM_TARGET_BSSIDS);

    // --- Buoc 2: Ap dung bo loc EMA len tung BSSID ---
    float emaValues[NUM_TARGET_BSSIDS];
    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        if (rawResults[i].found) {
            emaValues[i] = emaFilter.update(rawResults[i].bssid, rawResults[i].rssi);
        } else {
            // Ap dung gia tri penalty (-100) vao EMA khi mat tin hieu
            emaValues[i] = emaFilter.update(rawResults[i].bssid, -100);
        }
    }

    // --- Buoc 3: Dong goi JSON payload ---
    // Format: {"tag_id":"TAG_01","ts":12345,"rssi":{"aa:bb:..":- 45,...}}
    // "ts": timestamp millis() de PC tinh duoc do tre thuc te
    JsonDocument doc;

    doc["tag_id"] = TAG_ID;
    doc["ts"]     = now;  // Timestamp (ms) - giup debug do tre end-to-end

    JsonObject rssiObj = doc["rssi"].to<JsonObject>();
    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        // Lam tron 1 chu so thap phan: -45.6 (giam byte, RSSI khong can nhieu chu so)
        rssiObj[rawResults[i].bssid] = round(emaValues[i] * 10.0f) / 10.0f;
    }

    // Serialize JSON thanh String
    String payload;
    payload.reserve(256);
    serializeJson(doc, payload);

    // --- Buoc 4: Phat broadcast len mang Mesh ---
    bool ok = mesh.sendBroadcast(payload);

    // In thong tin debug ra Serial
    Serial.println(payload);
    Serial.printf("[TAG] Broadcast %s (%d bytes) -> %s | scan=%lums\n",
                  TAG_ID, payload.length(), ok ? "OK" : "FAIL", scanDuration);

    // In RSSI cua tung BSSID
    for (uint8_t i = 0; i < NUM_TARGET_BSSIDS; i++) {
        Serial.printf("  [%s] raw=%ddBm ema=%.1fdBm %s\n",
                      rawResults[i].bssid.c_str(),
                      rawResults[i].found ? rawResults[i].rssi : -999,
                      emaValues[i],
                      rawResults[i].found ? "" : "(NOT FOUND)");
    }
}

// ============================================================
// CALLBACKS
// ============================================================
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
