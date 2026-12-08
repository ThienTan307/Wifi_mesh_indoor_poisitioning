<div align="center">

# 📡 Indoor Positioning System Based on WiFi-Mesh Network

**A Self-Organizing Multi-Hop WiFi-Mesh Indoor Localization System Using Median-Filtered RSSI Fingerprinting, Gaussian-Weighted KNN, Kalman Filtering, and Particle Filtering**

[![Hardware](https://img.shields.io/badge/Hardware-ESP32%20%7C%20ESP32--S3-blue.svg)](https://www.espressif.com/)
[![Protocol](https://img.shields.io/badge/Protocol-WiFi--Mesh%20%7C%20MQTT-orange.svg)](https://mqtt.org/)
[![Algorithm](https://img.shields.io/badge/Localization-WKNN%20%2B%20Kalman%20%E2%86%92%20PF-green.svg)](#3-localization-methodology--mathematical-formulation)
[![Affiliation](https://img.shields.io/badge/Affiliation-DUT%20%E2%80%93%20University%20of%20Danang-red.svg)](http://dut.udn.vn/)

</div>

---

![Real-Time Indoor Tracking Trajectory Map](assets/fig7_realtime_trajectory.png)
> **📌 Image Placeholder 1 (`assets/fig7_realtime_trajectory.png`):** *Insert Figure 7 — Real-time estimated trajectory (blue line) vs. reference path (black arrows) rendered on the 2D indoor map.*

---

## 📖 1. Overview & Motivation
Accurate indoor positioning is essential for IoT tracking in complex buildings and industrial facilities, where existing technologies face clear limitations:
- **GPS:** Severe signal attenuation and multipath distortion through walls render it ineffective indoors.
- **BLE:** Low power consumption, but highly susceptible to wall interference and reflection.
- **UWB:** Achieves centimeter-level accuracy, but incurs prohibitive hardware and transceiver costs.
- **Conventional Wi-Fi:** Reuses existing routers, yet depends on rigid, wired Access Point infrastructure that is difficult to relocate or expand.

This project proposes an **infrastructure-free, self-organizing WiFi-Mesh indoor positioning system** built on **ESP32 / ESP32-S3** microcontrollers. Fixed **Anchor Nodes** autonomously form a multi-hop wireless mesh network to forward Received Signal Strength Indicator (`RSSI`) packets from a mobile **Tag** to a central **Gateway Node** without wired backhaul to every node. On the server side, raw RSSI sequences are denoised via **Median Filtering**, matched to 2D coordinates via **Weighted K-Nearest Neighbors (WKNN)**, and smoothed using a **Kalman Filter** cascaded with a **Particle Filter**.

---

## 🏗️ 2. System Architecture & Hardware

![WiFi-Mesh System Architecture](assets/fig1_mesh_architecture.png)
> **📌 Image Placeholder 2 (`assets/fig1_mesh_architecture.png`):** *Insert Figure 1 — Overall WiFi-Mesh network topology showing RSSI scanning at the Tag, shortest-path multi-hop routing across Anchor Nodes 1–4, and convergence at the Gateway Node.*

| Component | Hardware | Role & Responsibilities |
| :--- | :--- | :--- |
| **Gateway Node** | `ESP32-S3` | Root data sink of the local mesh network; forwards aggregated JSON packets to the server via **MQTT**. |
| **Anchor Nodes (`AP-1` to `AP-4`)** | `ESP32` | Deployed at fixed, known coordinates; act as wireless reference beacons and self-healing multi-hop routers. |
| **Mobile Tag** | `ESP32` | Scans RSSI from reachable Anchors, builds MAC-ordered JSON packets (defaulting missing Anchors to `-100 dBm`), and transmits to the strongest link. |

```json
{
  "ap": {
    "MAC_AP1": -58,
    "MAC_AP2": -71,
    "MAC_AP3": -64,
    "MAC_AP4": -100
  }
}
```

---

## 🧠 3. Localization Methodology & Mathematical Formulation

![Tag, Anchor, and WKNN Flowcharts](assets/fig2_fig3_flowcharts.png)
> **📌 Image Placeholder 3 (`assets/fig2_fig3_flowcharts.png`):** *Insert Figure 2 (Tag & Anchor operational flowcharts) and Figure 3 (Server-side WKNN flowchart).*

### 3.1 Spatial Discretization & Radio Map Construction (Offline)
The $8 \times 16\text{ m}$ (`128 m²`) floor plan is discretized using $30 \times 30\text{ cm}$ floor tiles ($\delta = 0.3\text{ m}$). Reference Points (RPs) are spaced every $4$ tiles along both axes ($d = 4\delta = 1.2\text{ m}$), forming a grid of $M = 84$ RPs ($\approx 0.656\text{ RP/m}^2$):

$$p_i = (x_i, y_i) = (a_i \cdot d,\; b_i \cdot d), \quad i = 1, 2, \dots, M$$

At each RP $p_i$ (with the Tag fixed at $2.0\text{ m}$ height), $S = 50$ consecutive raw scans are collected from $N = 4$ Anchor Nodes:

$$s_{ij} = \left\{ \text{rssi}_{ij}^{(1)}, \text{rssi}_{ij}^{(2)}, \dots, \text{rssi}_{ij}^{(S)} \right\}, \quad j = 1, \dots, N$$

Each sorted sequence is compressed using a **Median Filter** to suppress multipath spikes and outliers:

$$\widetilde{\text{rssi}}_{ij} = \begin{cases} \text{rssi}_{ij}^{((S+1)/2)}, & \text{if } S \text{ is odd} \\ \dfrac{\text{rssi}_{ij}^{(S/2)} + \text{rssi}_{ij}^{(S/2 + 1)}}{2}, & \text{if } S \text{ is even} \end{cases}$$

The offline Radio Map $\mathcal{D}$ stores $M = 84$ MAC-ordered 4D fingerprint vectors paired with their physical coordinates:

$$\mathcal{D} = \left\{ \left(x_i, y_i,\; \mathbf{RSSI}_i\right) \right\}_{i=1}^{M}, \quad \mathbf{RSSI}_i = \left[\widetilde{\text{rssi}}_{i1}, \widetilde{\text{rssi}}_{i2}, \widetilde{\text{rssi}}_{i3}, \widetilde{\text{rssi}}_{i4}\right]\text{ dBm}$$

---

### 3.2 Weighted K-Nearest Neighbors (WKNN)
During online tracking, the live scan vector $\mathbf{r} = [\text{RSSI}_1, \text{RSSI}_2, \text{RSSI}_3, \text{RSSI}_4]$ is matched against all $M$ records in $\mathcal{D}$ via Euclidean distance in RSSI space:

$$d_i = \sqrt{\sum_{j=1}^{N} \left(\text{RSSI}_j - \widetilde{\text{rssi}}_{ij}\right)^2}, \quad i = 1, 2, \dots, M$$

The $K = 5$ closest neighbors ($\mathcal{N}_K$) are assigned Gaussian weights with bandwidth $\sigma = 15$ (selected via empirical grid search over $K \in \{3, 4, 5\}$ and $\sigma \in \{10, 15, 20\}$):

$$\omega_i = e^{-d_i^2 / \sigma^2}, \quad i \in \mathcal{N}_K$$

$$\left(X_{\text{pred}}, Y_{\text{pred}}\right) = \frac{\sum_{i \in \mathcal{N}_K} \omega_i \cdot (x_i, y_i)}{\sum_{i \in \mathcal{N}_K} \omega_i}$$

---

### 3.3 Constant-Velocity Kalman Filter
To damp abrupt coordinate jumps from WKNN outputs, a linear Kalman Filter estimates the state vector $\mathbf{X}_k = [x_k, y_k, v_{x,k}, v_{y,k}]^T$ with update period $\Delta t = 3\text{–}5\text{ s}$ and measurement input $\mathbf{Z}_k = [X_{\text{WKNN}}, Y_{\text{WKNN}}]^T$:

- **Prediction Step:**
  $$\mathbf{X}_k^- = \mathbf{F}\mathbf{X}_{k-1}, \quad \mathbf{P}_k^- = \mathbf{F}\mathbf{P}_{k-1}\mathbf{F}^T + \mathbf{Q}, \quad \mathbf{F} = \begin{bmatrix} 1 & 0 & \Delta t & 0 \\ 0 & 1 & 0 & \Delta t \\ 0 & 0 & 1 & 0 \\ 0 & 0 & 0 & 1 \end{bmatrix}$$
- **Measurement Update Step:**
  $$\mathbf{K}_k = \mathbf{P}_k^- \mathbf{H}^T \left(\mathbf{H}\mathbf{P}_k^- \mathbf{H}^T + \mathbf{R}\right)^{-1}, \quad \mathbf{H} = \begin{bmatrix} 1 & 0 & 0 & 0 \\ 0 & 1 & 0 & 0 \end{bmatrix}$$
  $$\mathbf{X}_k = \mathbf{X}_k^- + \mathbf{K}_k \left(\mathbf{Z}_k - \mathbf{H}\mathbf{X}_k^-\right), \quad \mathbf{P}_k = \left(\mathbf{I} - \mathbf{K}_k\mathbf{H}\right)\mathbf{P}_k^-$$

---

### 3.4 Particle Filter (PF) Smoothing
Because indoor positioning error distributions are non-Gaussian, the Kalman-filtered output is passed into a **Particle Filter** using $N_p = 500$ weighted particles $\{(x^{(m)}, y^{(m)}, w^{(m)})\}_{m=1}^{N_p}$. At each cycle, particle weights $w^{(m)}$ are updated against incoming measurements and resampled to discard low-probability outliers, concentrating particles around the true target position for smooth real-time trajectory rendering.

---

## 📊 4. Experimental Setup & Results

### 4.1 Testbed Layout & RSSI Coverage (Lab I304 – DUT)
Experiments were conducted in **Laboratory I304** ($8 \times 16\text{ m}$), University of Science and Technology – The University of Danang, recording $4,200$ calibration scans ($16,800$ individual RSSI values):

| Anchor Node | Coordinates `(x, y)` | Total Scans | Valid RSSI Received | Missing RSSI | Missing Rate ($P_{\text{missing}}$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`AP-1`** | `(12.9 m, 7.5 m)` | 4,199 | 4,177 | 22 | `0.524%` |
| **`AP-2`** | `(4.8 m, 0.0 m)` | 4,199 | 4,186 | 13 | `0.310%` |
| **`AP-3`** | `(13.2 m, 0.3 m)` | 4,199 | 4,180 | 19 | `0.452%` |
| **`AP-4`** | `(5.1 m, 7.8 m)` | 4,199 | 4,186 | 13 | `0.310%` |
| **Total / Average** | — | **16,796** | **16,729** | **67** | **`0.399%`** |

*(where $P_{\text{missing}} = \frac{N_{\text{missing}}}{N_{\text{expected}}} \times 100\%$)*

| Reference Grid & Anchor Placement | Spatial RSSI Coverage Heatmap |
| :---: | :---: |
| ![Lab I304 Grid Layout](assets/fig5_grid_layout.png) | ![Lab I304 RSSI Heatmap](assets/fig6_rssi_heatmap.png) |
| **📌 Image Placeholder 4 (`assets/fig5_grid_layout.png`):** *Insert Figure 5 — 84 RPs and 4 Anchor Nodes on the 8×16m grid.* | **📌 Image Placeholder 5 (`assets/fig6_rssi_heatmap.png`):** *Insert Figure 6 — Spatial RSSI distribution (dBm) in Lab I304.* |

### 4.2 Scan Completeness & Trajectory Denoising
| Anchors Detected per Scan | Scan Count | Percentage |
| :--- | :---: | :---: |
| **All 4 Anchors (Complete Vector)** | 4,135 | **`98.48%`** |
| **3 Anchors (1 Missing Value)** | 61 | `1.45%` |
| **2 Anchors (2 Missing Values)** | 3 | `0.07%` |

![Trajectory Smoothing Comparison](assets/fig4_kalman_pf_smoothing.png)
> **📌 Image Placeholder 6 (`assets/fig4_kalman_pf_smoothing.png`):** *Insert Figure 4 — Raw WKNN estimates (red markers) vs. smoothed trajectory after Kalman + Particle Filtering (blue curve).*

- **Trajectory Tracking:** The smoothed blue trajectory closely follows the overall trend and geometry of the ground-truth reference path, though localized deviations still appear around sharp turns due to dynamic indoor RSSI noise.
- **Mesh Routing vs. RF Sensing Loss:** WiFi-Mesh self-healing reroutes packets around broken links to maintain continuous delivery to the Gateway, whereas unmeasured RSSI components (when the Tag fails to hear an Anchor) cannot be recovered by routing and rely on `-100 dBm` imputation plus WKNN/Kalman/PF robustness.

---

## 🎯 5. Conclusion & Future Work
This research implemented a self-organizing WiFi-Mesh indoor localization system combining Median-filtered RSSI fingerprinting, WKNN, Kalman Filtering, and Particle Filtering. Trials across 84 Reference Points in an $8 \times 16\text{ m}$ testbed demonstrated **98.48%** full-anchor scan completeness, a **0.399%** missing RSSI rate, and stable trajectory tracking without wired infrastructure to individual beacons.

**Future Work:**
- Benchmark quantitative positioning accuracy (mean error, RMSE, CDF) against unfiltered KNN/WKNN baselines and measure mesh link-recovery latency and packet delivery ratio (PDR) under node failures.
- Extend deployment beyond a single room (`8 × 16 m`, fixed `2.0 m` Tag height) to multi-room, multi-floor environments with varying Tag orientations.

---

## 📂 6. Repository Structure & Quick Start

```text
├── assets/                          # Figures exported from the paper (fig1 to fig7)
├── firmware/                        # ESP32 & ESP32-S3 WiFi-Mesh firmware (Anchor, Tag, Gateway)
├── server/                          # Python localization engine (WKNN, Kalman, Particle Filter, MQTT)
└── README.md
```

```bash
git clone [https://github.com/](https://github.com/)<your-username>/<your-repo-name>.git
cd <your-repo-name>
pip install numpy scipy paho-mqtt matplotlib
mosquitto -v
python server/main.py --radio-map server/data/radio_map_i304.json
```

---

## 👥 7. Authors
- **Dang Bao Chien** — *Faculty of Electrical Engineering, DUT* (`105220333@sv1.dut.udn.vn`)
- **Vo Tran Thien Tan** — *Faculty of Electrical Engineering, DUT*
- **Pham Thi Diem Quynh** — *Faculty of Electrical Engineering, DUT*
- **Nguyen Ho Si Hung** — *Faculty of Electrical Engineering, DUT*
- **Nguyen Quang Tan** — *Faculty of Electrical Engineering, DUT*
````[cite: 2]
