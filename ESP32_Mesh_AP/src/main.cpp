
#include <Arduino.h>
#include <WiFi.h>
#include <painlessMesh.h>
#include "config.h"


Scheduler    userScheduler;
painlessMesh mesh;

void setup() {

    Serial.begin(115200);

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
