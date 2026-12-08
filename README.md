<div align="center">

# 📡 Wi-Fi Mesh Indoor Positioning System (IPS)

**An Infrastructure-Free, Self-Organizing Multi-Hop Wi-Fi Mesh Indoor Localization Engine Combining Median-Filtered RSSI Fingerprinting, Gaussian-Weighted KNN, Kalman Filtering, and Particle Filtering**

[![Hardware](https://img.shields.io/badge/Hardware-ESP32--S3-00979D.svg)](https://www.espressif.com/)
[![Network](https://img.shields.io/badge/Network-Wi--Fi%20Mesh%20%7C%20MQTT-orange.svg)](https://mqtt.org/)
[![Algorithm](https://img.shields.io/badge/Localization-Median%20%E2%86%92%20WKNN%20%E2%86%92%20Kalman%20%E2%86%92%20PF-green.svg)](#4-real-time-localization--signal-processing-pipeline)
[![Python](https://img.shields.io/badge/Engine-Python%203.9%2B-blue.svg)](https://www.python.org/)

</div>

---

## 📖 1. Project Overview & Motivation
Reliable indoor localization is a critical building block for smart facilities, warehouse automation, and asset tracking. However, standard outdoor and indoor positioning technologies introduce major deployment constraints:

- **GPS:** Severe signal attenuation and multipath distortion through concrete and walls make satellite positioning ineffective indoors.
- **Bluetooth Low Energy (BLE):** Low power consumption and fast scanning, yet highly susceptible to wall obstruction and signal reflection.
- **Ultra-Wideband (UWB):** Delivers centimeter-level accuracy via ultra-short wideband pulses, but requires specialized transceivers that significantly drive up hardware costs.
- **Conventional Wi-Fi:** Reuses existing routers, yet depends on fixed Access Points (APs) and rigid Ethernet backhaul, limiting flexibility when expanding or reconfiguring coverage areas.

This project implements an **infrastructure-free, self-organizing Wi-Fi Mesh indoor positioning system** built entirely on **ESP32-S3** microcontrollers. Fixed **Anchor Nodes** autonomously form a multi-hop wireless mesh network to forward Received Signal Strength Indicator (`RSSI`) telemetry from a mobile **Tag** to a central **Gateway Node** without running Ethernet cables to every node. On the server side, raw RSSI sequences are denoised via **Median Filtering**, mapped to 2D coordinates via **Weighted K-Nearest Neighbors (WKNN)**, and sequentially smoothed using a **Kalman Filter** cascaded with a **500-particle Particle Filter**.

---

## 🏗️ 2. System Architecture & Hardware Design

### 2.1 Self-Organizing Wi-Fi Mesh Topology
The system consists of a portable positioning **Tag** operating inside a two-tier wireless mesh infrastructure comprising **Anchor Nodes** and a **
