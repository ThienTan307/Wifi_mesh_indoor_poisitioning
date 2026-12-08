<img width="1501" height="1038" alt="image" src="https://github.com/user-attachments/assets/c83fbc93-fd6c-4e99-88df-2f55fcd2dd4c" /><div align="center">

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
The system consists of a portable positioning **Tag** operating inside a two-tier wireless mesh infrastructure comprising **Anchor Nodes** and a **Gateway Node**.

<img width="1915" height="1043" alt="image" src="https://github.com/user-attachments/assets/6ed5b9dc-deb0-436b-96ec-8561d31ee428" />


- **Anchor Nodes (`AP-1` to `AP-4`):** Deployed at fixed, known 2D coordinates across the target area. Each Anchor acts simultaneously as a Wi-Fi reference beacon and a self-healing mesh router that automatically discovers neighbors, computes the shortest routing path, and relays packets across intermediate hops without wired backhaul.
- **Mobile Tag:** Carried by the tracked target; continuously scans RSSI values from surrounding Anchor Nodes, packs the measurements into a MAC-ordered JSON payload, and transmits the frame to the Anchor Node with the strongest link quality.
- **Gateway Node:** Serves as the central data sink of the local mesh network, aggregating incoming multi-hop packets and forwarding them to the localization engine via **MQTT**.

### 2.2 Hardware Stack & Telemetry Payload
All network nodes (Gateway, Anchors, and Tag) run on the **ESP32-S3** platform:

| Node Role | Microcontroller | Core Responsibilities |
| :--- | :--- | :--- |
| **Gateway Node** | `ESP32-S3` | Root sink of the Wi-Fi Mesh network; bridges aggregated mesh telemetry to the server over MQTT. |
| **Anchor Nodes (`AP-1` – `AP-4`)** | `ESP32-S3` | Fixed-coordinate reference beacons and autonomous multi-hop wireless relay nodes. |
| **Mobile Tag** | `ESP32-S3` | Portable RSSI scanner and JSON packet transmitter. |

Each scan cycle generates a deterministic JSON payload indexed by hardware MAC addresses:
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

## 🗺️ 3. Radio Map Construction (Offline Phase)

### 3.1 Spatial Discretization & Reference Grid Setup
An $8 \times 16\text{ m}$ ($128\text{ m}^2$) indoor space is digitized into a 2D Cartesian coordinate plane $Oxy$ aligned with $30 \times 30\text{ cm}$ floor tiles ($\delta = 0.3\text{ m}$). Reference Points (RPs) are spaced every **4 tiles** along both axes ($d = 4\delta = 1.2\text{ m}$), creating a uniform grid of $M = 84$ Reference Points (spatial density $\approx 0.656\text{ RP/m}^2$):

```math
p_i = (x_i, y_i) = (a_i \cdot d,\; b_i \cdot d), \quad i = 1, 2, \dots, M
```

where $a_i$ and $b_i$ represent tile indices along the $x$- and $y$-axes from the origin.

<img width="1501" height="1038" alt="image" src="https://github.com/user-attachments/assets/6497967a-44bc-45e6-9106-04fb9e67e359" />

> **📌 Insert Figure 2 (`assets/fig2_grid_layout.png`):** *2D coordinate grid ($8 \times 16\text{ m}$) showing the 84 Reference Points (green markers) and the physical positions of Anchor Nodes `AP-1` through `AP-4` (blue triangles).*

### 3.2 Raw RSSI Acquisition & MAC Indexing
At each Reference Point $p_i$, the Tag is mounted at a constant height of $2.0\text{ m}$ with fixed orientation and collects $S = 50$ consecutive scans from $N = 4$ Anchor Nodes:

```math
s_{ij} = \left[ \text{rssi}_{ij}^{(1)}, \text{rssi}_{ij}^{(2)}, \dots, \text{rssi}_{ij}^{(S)} \right], \quad i = 1, \dots, M, \quad j = 1, \dots, N
```

<img width="2579" height="1131" alt="image" src="https://github.com/user-attachments/assets/1e85d71d-7f6c-456a-9574-873d565d4362" />

> **📌 Insert Figure 3 (`assets/fig3_tag_anchor_workflow.png`):** *Operational workflows of the Mobile Tag (RSSI scanning, `-100 dBm` missing-signal imputation, JSON serialization) and Anchor Nodes (mesh routing and multi-hop forwarding).*

To preserve vector dimensional consistency regardless of packet arrival order, Anchor readings are ordered by a fixed hardware **MAC address** lookup table. If an Anchor beacon is undetected during a scan, its RSSI entry defaults to `-100 dBm`.

### 3.3 Median Filtering & Fingerprint Storage
Because walls, furniture, and human movement cause severe multipath fading and transient RSSI spikes, each 50-sample raw sequence is sorted in ascending order and compressed via a **Median Filter** prior to storage:

```math
\widetilde{\text{rssi}}_{ij} = \begin{cases}
\text{rssi}_{ij}^{((S+1)/2)}, & \text{if } S \text{ is odd} \\
\dfrac{\text{rssi}_{ij}^{(S/2)} + \text{rssi}_{ij}^{(S/2 + 1)}}{2}, & \text{if } S \text{ is even}
\end{cases}
```

Applying this filter across all four Anchors condenses 50 raw scans per RP into a single clean 4D fingerprint vector $\mathbf{RSSI}_i = [\widetilde{\text{rssi}}_{i1}, \widetilde{\text{rssi}}_{i2}, \widetilde{\text{rssi}}_{i3}, \widetilde{\text{rssi}}_{i4}]\text{ dBm}$, forming the offline Radio Map $\mathcal{D}$:

```math
\mathcal{D} = \left[ \left(x_i, y_i,\; \mathbf{RSSI}_i\right) \right]_{i=1}^{M}
```

---

## 🧠 4. Real-Time Localization & Signal Processing Pipeline

During live tracking, raw 4D RSSI vectors are streamed through the Wi-Fi Mesh network directly to the Gateway/Server, passing through a three-stage estimation and filtering pipeline.

### 4.1 Weighted K-Nearest Neighbors (WKNN)
First, the live scan vector $\mathbf{r} = [\text{RSSI}_1, \text{RSSI}_2, \text{RSSI}_3, \text{RSSI}_4]$ is matched against all $M = 84$ fingerprints in $\mathcal{D}$ using Euclidean distance in RSSI space:

```math
d_i = \sqrt{\sum_{j=1}^{N} \left(\text{RSSI}_j - \widetilde{\text{rssi}}_{ij}\right)^2}, \quad i = 1, 2, \dots, M
```

<img width="946" height="1160" alt="image" src="https://github.com/user-attachments/assets/f51caadb-0ddd-4085-94e0-f53912ea8dd6" />

> **📌 Insert Figure 4 (`assets/fig4_wknn_flowchart.png`):** *Server-side WKNN localization pipeline: Euclidean distance computation, selection of $K = 5$ nearest neighbors, Gaussian weighting ($\sigma = 15$), and weighted coordinate averaging.*

The $K = 5$ closest Reference Points ($\mathcal{N}_K$) are selected and weighted using a Gaussian kernel with bandwidth $\sigma = 15$ (tuned via grid search over $K \in [3, 4, 5]$ and $\sigma \in [10, 15, 20]$):

```math
\omega_i = e^{-d_i^2 / \sigma^2}, \quad i \in \mathcal{N}_K
```

```math
\left(X_{\text{pred}}, Y_{\text{pred}}\right) = \frac{\sum_{i \in \mathcal{N}_K} \omega_i \cdot (x_i, y_i)}{\sum_{i \in \mathcal{N}_K} \omega_i}
```

### 4.2 Constant-Velocity Kalman Filter
To damp random fluctuations and sudden multipath coordinate jumps ($>3.5\text{ m}$ spikes) from raw WKNN estimates, a linear **Kalman Filter** tracks the 4D kinematic state $\mathbf{X}_k = [x_k, y_k, v_{x,k}, v_{y,k}]^T$ with update period $\Delta t = 3\text{–}5\text{ s}$ and measurement input $\mathbf{Z}_k = [X_{\text{WKNN}}, Y_{\text{WKNN}}]^T$:

- **State & Covariance Prediction:**
```math
\mathbf{X}_k^- = \mathbf{F}\mathbf{X}_{k-1}, \quad \mathbf{P}_k^- = \mathbf{F}\mathbf{P}_{k-1}\mathbf{F}^T + \mathbf{Q}, \quad \mathbf{F} = \begin{bmatrix} 1 & 0 & \Delta t & 0 \\ 0 & 1 & 0 & \Delta t \\ 0 & 0 & 1 & 0 \\ 0 & 0 & 0 & 1 \end{bmatrix}
```

- **Kalman Gain & Measurement Update:**
```math
\mathbf{K}_k = \mathbf{P}_k^- \mathbf{H}^T \left(\mathbf{H}\mathbf{P}_k^- \mathbf{H}^T + \mathbf{R}\right)^{-1}, \quad \mathbf{H} = \begin{bmatrix} 1 & 0 & 0 & 0 \\ 0 & 1 & 0 & 0 \end{bmatrix}
```

```math
\mathbf{X}_k = \mathbf{X}_k^- + \mathbf{K}_k \left(\mathbf{Z}_k - \mathbf{H}\mathbf{X}_k^-\right), \quad \mathbf{P}_k = \left(\mathbf{I} - \mathbf{K}_k\mathbf{H}\right)\mathbf{P}_k^-
```

### 4.3 Sequential Particle Filter (PF) Smoothing
Because indoor positioning error distributions are inherently non-Gaussian, the Kalman-filtered output is fed into a **Particle Filter** maintaining $N_p = 500$ weighted spatial hypotheses $(x^{(m)}, y^{(m)}, w^{(m)})$ for $m = 1, \dots, N_p$.

<img width="1300" height="703" alt="image" src="https://github.com/user-attachments/assets/9a57e367-216c-4223-9a18-ceb5b228be05" />

> **📌 Insert Figure 5 (`assets/fig5_particle_filter.png`):** *Particle Filter state refinement illustrating scattered particle hypotheses before resampling (left) and concentrated convergence around the target position after resampling (right).*

At each update cycle, particle weights $w^{(m)}$ are evaluated against incoming observations and resampled to discard low-confidence outliers, producing a continuous, jitter-free trajectory on the live map.

---

## 📊 5. System Benchmarks & Experimental Results

### 5.1 Testbed Deployment & Spatial RSSI Coverage
The system was deployed and benchmarked across an $8 \times 16\text{ m}$ indoor testbed, recording $4,200$ valid calibration scans ($16,800$ individual RSSI values across $84$ Reference Points).

<img width="1999" height="1031" alt="image" src="https://github.com/user-attachments/assets/3921e063-c020-4b2d-85a2-1919d1793fe8" />

> **📌 Insert Figure 6 (`assets/fig6_rssi_heatmap.png`):** *Spatial Wi-Fi coverage contour heatmap showing RSSI signal strength distribution (dBm) across the $8 \times 16\text{ m}$ testbed.*

The missing RSSI ratio $P_{\text{missing}}$ per Anchor Node is computed as:

```math
P_{\text{missing}} = \frac{N_{\text{missing}}}{N_{\text{expected}}} \times 100\%
```

| Anchor Node | Coordinates `(x, y)` | Total Scans | Valid RSSI Received | Missing RSSI | Missing Rate ($P_{\text{missing}}$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`AP-1`** | `(12.9 m, 7.5 m)` | 4,199 | 4,177 | 22 | `0.524%` |
| **`AP-2`** | `(4.8 m, 0.0 m)` | 4,199 | 4,186 | 13 | `0.310%` |
| **`AP-3`** | `(13.2 m, 0.3 m)` | 4,199 | 4,180 | 19 | `0.452%` |
| **`AP-4`** | `(5.1 m, 7.8 m)` | 4,199 | 4,186 | 13 | `0.310%` |
| **Total / Average** | — | **16,796** | **16,729** | **67** | **`0.399%`** |

### 5.2 Multi-Anchor Scan Completeness
Out of $4,199$ evaluated scan cycles, **98.48%** captured valid RSSI readings from all four Anchor Nodes simultaneously, with every Anchor keeping its missing rate below `0.6%`:

| Detected Anchor Nodes per Scan | Scan Count | Percentage |
| :--- | :---: | :---: |
| **All 4 Anchors (Complete Vector)** | 4,135 | **`98.48%`** |
| **3 Anchors (1 Missing Value)** | 61 | `1.45%` |
| **2 Anchors Only (2 Missing Values)** | 3 | `0.07%` |

### 5.3 Trajectory Denoising & Dynamic Tracking Performance

<img width="380" height="391" alt="image" src="https://github.com/user-attachments/assets/a2b28fe1-72c3-4ede-9d90-9d809eb5cbf0" />

> **📌 Insert Figure 7 (`assets/fig7_kalman_pf_smoothing.png`):** *Denoising comparison between raw WKNN coordinate predictions (red markers) and the smoothed trajectory after cascaded Kalman + Particle Filtering (blue curve).*


> **📌 Insert Figure 8 (`assets/fig8_realtime_path.png`):** *Real-time experimental tracking trajectory (blue curve) compared against the ground-truth reference movement path (black arrows).*

- **Trajectory Adherence & Spike Suppression:** Cascading the Kalman Filter and Particle Filter suppresses severe multipath coordinate jumps ($>3.5\text{ m}$ spikes) and yields a smooth trajectory that closely tracks the overall geometry of the reference path, with minor localized deviations occurring primarily around sharp turns due to dynamic indoor RSSI noise.
- **Mesh Routing vs. RF Sensing Loss:** The architecture separates two distinct failure modes:
  1. *Network Packet Loss:* When an intermediate wireless link drops, the Wi-Fi Mesh routing layer automatically establishes an alternative multi-hop path to maintain continuous delivery to the Gateway.
  2. *Missing RSSI Components:* When the Tag physically fails to detect a distant Anchor beacon during a scan, mesh routing cannot recover the unmeasured RSSI value; tracking continuity relies on `-100 dBm` imputation and the robustness of WKNN + Kalman/PF estimation.

---

## 🚀 6. Roadmap & Future Improvements
- **Deep Learning Regression:** Replace discrete grid matching with end-to-end neural models (`MLP`, `1D-CNN`) to directly regress continuous `(X, Y)` coordinates from raw RSSI vectors.
- **Hardware & RF Optimization:** Upgrade to external high-gain antennas and custom RF PCB layouts to improve broadcast stability and spatial RSSI uniformity.
- **Multi-Room & Multi-Floor Scaling:** Expand deployment beyond single-room testing (`8 × 16 m`, fixed `2.0 m` Tag height) to multi-floor buildings with dynamic Tag orientations and quantitative RMSE/CDF error benchmarking against unfiltered baselines.

---

## 📂 7. Repository Structure & Quick Start

```text
├── assets/                          # Architecture diagrams, heatmaps, and trajectory plots
├── firmware/                        # ESP32-S3 Wi-Fi Mesh firmware (Anchor, Tag, Gateway)
├── server/                          # Python localization engine (WKNN, Kalman, Particle Filter, MQTT)
└── README.md
```

```bash
# 1. Clone the repository
git clone [https://github.com/](https://github.com/)<your-username>/<your-repo-name>.git
cd <your-repo-name>

# 2. Install Python dependencies
pip install numpy scipy paho-mqtt matplotlib

# 3. Start the MQTT Broker
mosquitto -v

# 4. Run the real-time localization server
python server/main.py --radio-map server/data/radio_map_i304.json
```
