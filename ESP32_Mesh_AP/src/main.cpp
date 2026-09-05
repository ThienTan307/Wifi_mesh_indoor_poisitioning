// ============================================================
// ESP32_Mesh_AP - main.cpp
// Chuc nang: Relay Node / Router Node trong mang Wi-Fi Mesh
//
// THIET KE TOAN GIAN: Node nay KHONG xu ly payload.
// Chi can gia nhap mang Mesh va de painlessMesh tu dong
// dinh tuyen goi tin hop-by-hop tu Tag den Gateway.
//
// Khong co onReceive, khong co Serial output, khong co xu ly JSON.
// CPU giai phong toi da de dam bao chat luong relaying.
// ============================================================
#include <Arduino.h>
#include <WiFi.h>
#include <painlessMesh.h>
#include "config.h"

// Scheduler bat buoc boi painlessMesh (quan ly task noi bo)
Scheduler    userScheduler;
painlessMesh mesh;

void setup() {
    // Chi bat Serial de debug khi can, co the comment lai trong deployment
    Serial.begin(115200);

    // Chi hien ERROR va STARTUP - khong hien DEBUG/INFO
    // AP khong co gi dac biet de log
    mesh.setDebugMsgTypes(ERROR | STARTUP);

    // Khoi tao Mesh - WIFI_AP_STA: AP cho node con + STA len node cha
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &userScheduler, MESH_PORT, WIFI_AP_STA);

    Serial.printf("[AP] Node ID: %u | Mesh: %s | Port: %d\n",
                  mesh.getNodeId(), MESH_PREFIX, MESH_PORT);
    Serial.printf("[AP] Wi-Fi AP BSSID: %s\n", WiFi.softAPmacAddress().c_str());
    Serial.println("[AP] Relay mode active. Routing packets automatically.");
}

void loop() {
    // Toan bo logic relay duoc xu ly tu dong boi painlessMesh
    mesh.update();
}
