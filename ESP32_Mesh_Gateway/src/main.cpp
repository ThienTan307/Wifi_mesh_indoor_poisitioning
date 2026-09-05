// ============================================================
// ESP32_Mesh_Gateway - main.cpp
// Chuc nang: Diem tap ket du lieu toan mang Mesh.
//            Nhan JSON tu Tag (qua Mesh), day nguyen ban ra UART.
//
// GIAO THUC SERIAL:
//   - Moi goi tin la 1 dong JSON ket thuc bang '\n'
//   - Format: {"tag_id":"TAG_01","rssi":{"mac":-45,...}}
//   - KHONG co bat ky ky tu rac nao truoc hoac sau JSON
//   - PC doc COM port parse truc tiep, khong can xu ly them
//
// QUAN LY NHIEU SERIAL:
//   - CORE_DEBUG_LEVEL=0 (platformio.ini): tat ESP-IDF debug log
//   - mesh.setDebugMsgTypes(ERROR): tat painlessMesh log ra Serial
//   - Gateway KHONG goi Serial.print() cho bat ky thong tin nao
//     ngoai JSON payload
// ============================================================
#include <Arduino.h>
#include <painlessMesh.h>
#include <ArduinoJson.h>
#include "config.h"

// ---- Doi tuong he thong ------------------------------------
Scheduler    userScheduler;
painlessMesh mesh;

// ---- Bien thong ke (debug noi bo, khong in ra Serial chinh) -
static uint32_t s_totalReceived  = 0;
static uint32_t s_totalDropped   = 0;

// ---- Prototype ham -----------------------------------------
void onReceive(uint32_t from, String& msg);
void onNewConnection(uint32_t nodeId);
void onChangedConnections();

// ============================================================
// SETUP - Khoi tao Gateway
// ============================================================
void setup() {
    // -- QUAN TRONG: Khoi tao Serial TRUOC mesh
    //    De dam bao moi JSON nhan duoc deu co the xuat ngay
    Serial.begin(SERIAL_BAUD);

    // -- Tat TOAN BO debug output cua painlessMesh
    //    Chi ERROR moi duoc log (va chi bang ham noi bo, khong ra Serial chinh)
    mesh.setDebugMsgTypes(ERROR);

    // -- Khoi tao Mesh voi che do WIFI_AP_STA
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &userScheduler, MESH_PORT, WIFI_AP_STA);

    // -- Dang ky callback xu ly goi tin den
    mesh.onReceive(&onReceive);
    mesh.onNewConnection(&onNewConnection);
    mesh.onChangedConnections(&onChangedConnections);

    // -- Thong bao khoi dong (chi in 1 lan, khong lap lai)
    //    Script Python can bo qua dong nay. Them prefix "# " de
    //    Python co the doc va skip comment lines neu muon.
    Serial.printf("# [GW] Gateway ready | NodeID: %u | Mesh: %s\n",
                  mesh.getNodeId(), MESH_PREFIX);
}

// ============================================================
// LOOP - Vong lap chinh
// ============================================================
void loop() {
    // Toan bo xu ly Mesh (nhan/gui goi tin, duy tri topology)
    // PHAI goi lien tuc, khong duoc delay() dai trong loop()
    mesh.update();
}

// ============================================================
// CALLBACK: Nhan goi tin tu mang Mesh
// ============================================================
void onReceive(uint32_t from, String& msg) {
    s_totalReceived++;

    // -- Kiem tra nhanh: payload phai la JSON object hop le
    //    Tranh truong hop painlessMesh gui internal control message
    if (msg.length() < 2 || msg[0] != '{' || msg[msg.length() - 1] != '}') {
        s_totalDropped++;
        return;  // Bo qua, khong in ra Serial
    }

    // -- Kiem tra nhanh JSON co chua "tag_id" khong
    //    tranh gui du lieu khong lien quan (heartbeat, debug cua painlessMesh)
    if (msg.indexOf("\"tag_id\"") == -1) {
        s_totalDropped++;
        return;
    }

    // -- XUAT JSON THUAN TUI RA SERIAL (1 dong = 1 ban tin)
    //    println() tu dong them '\n' cuoi dong
    //    Script Python doc tung dong bang readline(), parse JSON truc tiep
    Serial.println(msg);

    // -- Flush dam bao goi tin duoc day het vao buffer UART
    //    Tranh mat goi tin khi Gateway nhan data lien tuc
    Serial.flush();
}

// ============================================================
// CALLBACK: Node moi ket noi vao Mesh
// ============================================================
void onNewConnection(uint32_t nodeId) {
    // Dung "# " prefix de Python co the nhan ra comment va skip
    Serial.printf("# [GW] New node: %u | Total: %u\n",
                  nodeId, mesh.getNodeList().size() + 1);
}

// ============================================================
// CALLBACK: Topology mang thay doi
// ============================================================
void onChangedConnections() {
    Serial.printf("# [GW] Topology changed | Nodes: %u | Recv: %u | Drop: %u\n",
                  mesh.getNodeList().size() + 1,
                  s_totalReceived,
                  s_totalDropped);
}
