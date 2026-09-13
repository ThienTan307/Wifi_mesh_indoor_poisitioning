"""
LiveTrackingRSSI_UnstableMesh.py
-------------------------------
Định vị trong nhà dựa trên RSSI + WKNN + Particle Filter
với mô hình mạng Mesh KHÔNG ỔN ĐỊNH (Random AP Dropouts).
"""

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.animation as animation
import matplotlib.patches as patches

# ==========================================================================
# 1. THIẾT LẬP MẠNG & THÔNG SỐ RSSI
# ==========================================================================
BUILDING_WIDTH, BUILDING_HEIGHT = 32.0, 8.0
TX_POWER, PATH_LOSS_EXP, WALL_LOSS = 20.0, 3.0, 6.0
PL0 = 40.0 
RSSI_NOISE_STD = 2.5  # Nhiễu tín hiệu RSSI (dB)

ROOMS = [(0, 0, 4, 8), (4, 0, 4, 8), (8, 0, 16, 8), (24, 0, 8, 8)]
ROOM_NAMES = ['I302', 'I303', 'I304', 'I306']

AP_CONFIG = np.array([
    [2, 2], [2, 6], [6, 2], [6, 6], [12, 2], [16, 6], [22, 2], [28, 2], [28, 6]
], dtype=float)
NUM_APS = AP_CONFIG.shape[0]
GATEWAY_AP_IDX = 5  # AP-6 là Gateway trung tâm (Luôn online)

# Xác suất rớt mạng và khôi phục
DROP_PROB = 0.02
RECOVER_PROB = 0.08

rng = np.random.default_rng()

# ==========================================================================
# 2. BỘ LỌC HẠT (PARTICLE FILTER)
# ==========================================================================
NUM_PARTICLES = 1000

def pf_init(num_particles, width, height):
    particles = np.zeros((num_particles, 4))
    particles[:, 0] = rng.uniform(0, width, num_particles)
    particles[:, 1] = rng.uniform(0, height, num_particles)
    particles[:, 2] = rng.normal(0, 0.05, num_particles)
    particles[:, 3] = rng.normal(0, 0.05, num_particles)
    weights = np.ones(num_particles) / num_particles
    return particles, weights

def pf_predict(particles, std_pos=0.08, std_vel=0.02):
    particles[:, 0] += particles[:, 2] + rng.normal(0, std_pos, len(particles))
    particles[:, 1] += particles[:, 3] + rng.normal(0, std_pos, len(particles))
    particles[:, 2] += rng.normal(0, std_vel, len(particles))
    particles[:, 3] += rng.normal(0, std_vel, len(particles))
    
    particles[:, 0] = np.clip(particles[:, 0], 0, BUILDING_WIDTH)
    particles[:, 1] = np.clip(particles[:, 1], 0, BUILDING_HEIGHT)
    return particles

def pf_update(particles, weights, z_x, z_y, sensor_std=1.5):
    distances = np.hypot(particles[:, 0] - z_x, particles[:, 1] - z_y)
    weights *= np.exp(-(distances ** 2) / (2 * sensor_std ** 2))
    weights += 1e-300  
    weights /= np.sum(weights)
    return weights

def pf_resample(particles, weights):
    n = len(particles)
    indices = rng.choice(n, size=n, p=weights)
    particles[:] = particles[indices]
    weights.fill(1.0 / n)
    return particles, weights

def pf_estimate(particles, weights):
    est_x = np.average(particles[:, 0], weights=weights)
    est_y = np.average(particles[:, 1], weights=weights)
    return est_x, est_y

# ==========================================================================
# 3. MESH TOPOLOGY (Cấu trúc mạng lưới backhaul động)
# ==========================================================================
def build_mesh_topology_active(ap_coords, root_idx, active_mask):
    """Xây dựng lại topology chỉ dựa trên các AP đang online."""
    connected = [root_idx]
    unconnected = [i for i in range(len(ap_coords)) if active_mask[i] and i != root_idx]
    links = []
    
    while unconnected:
        min_dist = float('inf')
        best_u, best_c = -1, -1
        for u in unconnected:
            for c in connected:
                dist = np.hypot(ap_coords[u][0] - ap_coords[c][0], ap_coords[u][1] - ap_coords[c][1])
                if dist < min_dist:
                    min_dist, best_u, best_c = dist, u, c
        if best_u != -1:
            connected.append(best_u)
            unconnected.remove(best_u)
            links.append((best_c, best_u))
    return links

# ==========================================================================
# 4. RSSI TOÁN HỌC & WKNN (FINGERPRINTING)
# ==========================================================================
def segments_intersect(p1, p2, p3, p4):
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    d1, d2 = cross(p3, p4, p1), cross(p3, p4, p2)
    d3, d4 = cross(p1, p2, p3), cross(p1, p2, p4)
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
           ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))

def build_wall_segments(rooms, bw, bh):
    walls = set()
    for (x, y, w, h) in rooms:
        edges = [(x, y, x + w, y), (x, y + h, x + w, y + h), (x, y, x, x + h), (x + w, y, x + w, y + h)]
        for (x1, y1, x2, y2) in edges:
            if not ((x1 == 0 and x2 == 0) or (x1 == bw and x2 == bw) or \
                    (y1 == 0 and y2 == 0) or (y1 == bh and y2 == bh)):
                walls.add((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
    return np.array(sorted(walls), dtype=float)

def true_rssi(ap_xy, px, py, wall_segments, add_noise):
    dist = max(np.hypot(px - ap_xy[0], py - ap_xy[1]), 0.1)
    n_walls = sum(1 for seg in wall_segments if segments_intersect(ap_xy, (px, py), seg[:2], seg[2:]))
    rssi = TX_POWER - (PL0 + 10 * PATH_LOSS_EXP * np.log10(dist)) - n_walls * WALL_LOSS

    if add_noise:
        rssi += RSSI_NOISE_STD * rng.standard_normal()
    return rssi

def build_radio_map(wall_segments, spacing=0.3):
    xs = np.arange(0, BUILDING_WIDTH + 1e-9, spacing)
    ys = np.arange(0, BUILDING_HEIGHT + 1e-9, spacing)
    X_grid, Y_grid = np.meshgrid(xs, ys)
    radio_coords = np.column_stack([X_grid.ravel(), Y_grid.ravel()])
    num_points = radio_coords.shape[0]

    print(f"Đang xây dựng RSSI Radio Map... ({num_points} điểm x {NUM_APS} features)")
    radio_db = np.zeros((num_points, NUM_APS))
    for i in range(num_points):
        px, py = radio_coords[i]
        for j in range(NUM_APS):
            radio_db[i, j] = true_rssi(AP_CONFIG[j], px, py, wall_segments, add_noise=False)
    print("Hoàn tất xây dựng Database.")
    return radio_coords, radio_db

def wknn_localize_missing_data(measured_rssi, radio_coords, radio_db, active_mask, k=4):
    """Tính WKNN chỉ trên những chiều (features) của AP đang hoạt động."""
    if not np.any(active_mask):
        return BUILDING_WIDTH / 2, BUILDING_HEIGHT / 2 # Fallback nếu mất hoàn toàn mạng
        
    diff = radio_db[:, active_mask] - measured_rssi[active_mask]
    distances = np.linalg.norm(diff, axis=1)

    idx = np.argsort(distances)[:k]
    weights = 1.0 / (distances[idx] + 1e-5)
    weights /= weights.sum()

    est_x = np.sum(radio_coords[idx, 0] * weights)
    est_y = np.sum(radio_coords[idx, 1] * weights)
    return est_x, est_y

# ==========================================================================
# 5. CHƯƠNG TRÌNH CHÍNH & ĐỒ HỌA REAL-TIME
# ==========================================================================
def main():
    wall_segments = build_wall_segments(ROOMS, BUILDING_WIDTH, BUILDING_HEIGHT)
    radio_coords, radio_db = build_radio_map(wall_segments, spacing=0.3)

    fig, ax = plt.subplots(figsize=(10, 4.5))
    fig.canvas.manager.set_window_title('Unstable Mesh RSSI Positioning')
    ax.set_xlim(-1, BUILDING_WIDTH + 1); ax.set_ylim(-1, BUILDING_HEIGHT + 1)
    ax.set_aspect('equal'); ax.grid(True)
    ax.set_title('Unstable WiFi Mesh + RSSI WKNN + Particle Filter')

    for (x, y, w, h), name in zip(ROOMS, ROOM_NAMES):
        ax.add_patch(patches.Rectangle((x, y), w, h, fill=False, edgecolor='black', linewidth=1.5))
        ax.text(x + w / 2, y + h / 2, name, ha='center', va='center', color=(0.7, 0.7, 0.7), fontweight='bold')

    # Dữ liệu Line để vẽ Mesh
    mesh_lines = [ax.plot([], [], color='#3b82f6', linestyle='--', linewidth=1.5, alpha=0.6, zorder=4)[0] for _ in range(NUM_APS)]

    ap_markers = []
    ap_texts = []
    for j in range(NUM_APS):
        color = '#dc2626' if j == GATEWAY_AP_IDX else '#4b5563'
        size = 14 if j == GATEWAY_AP_IDX else 10
        marker, = ax.plot(AP_CONFIG[j, 0], AP_CONFIG[j, 1], '^', markersize=size,
                markerfacecolor=color, markeredgecolor=color, zorder=9)
        lbl = "Gateway" if j == GATEWAY_AP_IDX else f"AP-{j+1}"
        txt = ax.text(AP_CONFIG[j, 0], AP_CONFIG[j, 1] - 0.7, lbl, ha='center', fontsize=7, fontweight='bold', color=color)
        ap_markers.append(marker)
        ap_texts.append(txt)

    status_text = ax.text(BUILDING_WIDTH - 0.5, BUILDING_HEIGHT + 0.6, 'Trạng thái Mesh: 100% Online', ha='right', fontsize=9, fontweight='bold', color='#10b981')

    client_link, = ax.plot([], [], color='#10b981', linestyle='-', linewidth=2, alpha=0.6, zorder=6)
    true_line, = ax.plot([], [], color=(0.11, 0.3, 0.84, 0.4), linewidth=2, zorder=6)
    est_line, = ax.plot([], [], color=(0.86, 0.15, 0.15, 0.8), linestyle=':', linewidth=2, zorder=6)
    true_point, = ax.plot([], [], 'o', markersize=8, markerfacecolor='#1d4ed8', markeredgecolor='none', zorder=7)
    est_point, = ax.plot([], [], 'x', markersize=10, markeredgewidth=2, color='#dc2626', zorder=8)

    particles, weights = pf_init(NUM_PARTICLES, BUILDING_WIDTH, BUILDING_HEIGHT)

    state = {
        'true_x': 2.0, 'true_y': 4.0, 'vx': 0.08, 'vy': 0.04,
        'true_hist': [], 'est_hist': [],
        'particles': particles, 'weights': weights,
        'ap_status': np.ones(NUM_APS, dtype=bool) # Trạng thái True = Online
    }

    def update(_):
        s = state

        # 1. Cập nhật vị trí thực tế của người di chuyển
        s['true_x'] += s['vx']
        s['true_y'] += s['vy']
        if s['true_x'] < 0 or s['true_x'] > BUILDING_WIDTH:
            s['vx'] *= -1; s['true_x'] = np.clip(s['true_x'], 0, BUILDING_WIDTH)
        if s['true_y'] < 0 or s['true_y'] > BUILDING_HEIGHT:
            s['vy'] *= -1; s['true_y'] = np.clip(s['true_y'], 0, BUILDING_HEIGHT)

        # 2. Xử lý AP Dropouts ngẫu nhiên
        for j in range(NUM_APS):
            if j == GATEWAY_AP_IDX:
                continue # Gateway không bao giờ rớt
            if s['ap_status'][j]:
                if rng.random() < DROP_PROB:
                    s['ap_status'][j] = False
            else:
                if rng.random() < RECOVER_PROB:
                    s['ap_status'][j] = True

        # 3. Cập nhật giao diện (UI) dựa trên trạng thái AP
        active_count = np.sum(s['ap_status'])
        percent = int(active_count / NUM_APS * 100)
        status_text.set_text(f'Trạng thái Mesh: {percent}% Online')
        status_text.set_color('#10b981' if percent == 100 else '#f59e0b' if percent > 50 else '#ef4444')

        for j in range(NUM_APS):
            if s['ap_status'][j]:
                color = '#dc2626' if j == GATEWAY_AP_IDX else '#4b5563'
            else:
                color = '#d1d5db' # Màu xám cho AP offline
            ap_markers[j].set_markerfacecolor(color)
            ap_markers[j].set_markeredgecolor(color)
            ap_texts[j].set_color(color)

        # 4. Tính toán và vẽ lại lưới Mesh (Dynamic Routing)
        links = build_mesh_topology_active(AP_CONFIG, GATEWAY_AP_IDX, s['ap_status'])
        for i, line in enumerate(mesh_lines):
            if i < len(links):
                c1, c2 = links[i]
                line.set_data([AP_CONFIG[c1, 0], AP_CONFIG[c2, 0]], [AP_CONFIG[c1, 1], AP_CONFIG[c2, 1]])
            else:
                line.set_data([], [])

        # 5. Đo RSSI (chỉ lấy từ các AP đang online)
        measured_rssi = np.zeros(NUM_APS) - 100 # Default là -100dBm (Offline)
        for j in range(NUM_APS):
            if s['ap_status'][j]:
                measured_rssi[j] = true_rssi(AP_CONFIG[j], s['true_x'], s['true_y'], wall_segments, add_noise=True)

        # 6. Ước lượng vị trí (WKNN + Particle Filter)
        wknn_x, wknn_y = wknn_localize_missing_data(measured_rssi, radio_coords, radio_db, s['ap_status'], k=4)

        s['particles'] = pf_predict(s['particles'])
        s['weights'] = pf_update(s['particles'], s['weights'], wknn_x, wknn_y)
        s['particles'], s['weights'] = pf_resample(s['particles'], s['weights'])
        
        est_x, est_y = pf_estimate(s['particles'], s['weights'])

        # 7. Cập nhật đồ họa Tracking
        if np.any(s['ap_status']):
            # Bỏ qua các AP offline khi tìm AP có tín hiệu mạnh nhất kết nối với Client
            valid_rssi = measured_rssi.copy()
            valid_rssi[~s['ap_status']] = -150
            best_ap_idx = np.argmax(valid_rssi)
            client_link.set_data([s['true_x'], AP_CONFIG[best_ap_idx, 0]], 
                                 [s['true_y'], AP_CONFIG[best_ap_idx, 1]])
        else:
            client_link.set_data([], [])

        true_point.set_data([s['true_x']], [s['true_y']])
        est_point.set_data([est_x], [est_y])
        
        s['true_hist'].append((s['true_x'], s['true_y']))
        s['est_hist'].append((est_x, est_y))
        if len(s['true_hist']) > 100:
            s['true_hist'], s['est_hist'] = s['true_hist'][-100:], s['est_hist'][-100:]
            
        tx, ty = zip(*s['true_hist'])
        ex, ey = zip(*s['est_hist'])
        true_line.set_data(tx, ty)
        est_line.set_data(ex, ey)

        return [true_point, est_point, true_line, est_line, client_link, status_text] + mesh_lines + ap_markers + ap_texts

    anim = animation.FuncAnimation(fig, update, frames=1000, interval=40, blit=False, repeat=False)
    plt.show()
    return anim

if __name__ == '__main__':
    main()