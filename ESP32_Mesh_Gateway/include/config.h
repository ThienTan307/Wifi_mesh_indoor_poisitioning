#pragma once
// ============================================================
// config.h - ESP32_Mesh_Gateway (Sink / Root Node)
// PHAI dong bo voi Tag va AP: MESH_PREFIX, PASSWORD, PORT
// ============================================================

// Thong so mang Mesh - GIONG HET NHAU tren ca 3 firmware
#define MESH_PREFIX   "ESP_MESH_IPS"
#define MESH_PASSWORD "mesh_pass_2025"
#define MESH_PORT     5555

// Toc do UART ket noi voi PC (phai khop voi serial_server.py)
#define SERIAL_BAUD   115200
