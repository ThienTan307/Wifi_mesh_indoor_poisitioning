import serial
import serial.tools.list_ports
import time
import threading
import argparse
import sys
import os
import queue
import numpy as np
import tkinter as tk

# Import các hàm xử lý thuật toán từ engine của bạn
from knn_engine import EMAFilter, parse_packet, load_dataset_auto, predict_wknn

# --- CẤU HÌNH GIAO DIỆN TKINTER & LƯỚI Ô GẠCH ---
CELL_SIZE = 30      
COLS = 52           
ROWS = 26           

EXTRA_WIDTH_CM = 9
EXTRA_WIDTH_PIXELS = int((EXTRA_WIDTH_CM / 2.54) * 96)

TOTAL_WIDTH = COLS * CELL_SIZE + EXTRA_WIDTH_PIXELS
TOTAL_HEIGHT = ROWS * CELL_SIZE

# Quy đổi không gian thực (mét) sang không gian Pixel trên Canvas Tkinter
BUILDING_WIDTH_M = 52 * 0.3
BUILDING_HEIGHT_M = 26 * 0.3

ACCESS_POINTS = [
    ("AP-1", 12.90, 7.50),
    ("AP-4", 4.80,  0.00),
    ("AP-5", 13.20, 0.30),
    ("AP-6", 5.1, 7.80)
]

# Hàng đợi giao tiếp giữa luồng Serial và giao diện Tkinter
data_queue = queue.Queue(maxsize=1)
is_running = True

# --- THUẬT TOÁN PARTICLE FILTER (BỘ LỌC HẠT) ---
NUM_PARTICLES = 1000  
rng = np.random.default_rng()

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
    
    particles[:, 0] = np.clip(particles[:, 0], 0, BUILDING_WIDTH_M)
    particles[:, 1] = np.clip(particles[:, 1], 0, BUILDING_HEIGHT_M)
    return particles

def pf_update(particles, weights, z_x, z_y, sensor_std=2.5):
    """Tăng sensor_std lên 2.5 giúp hạt ổn định hơn, tránh trôi trượt khi đứng yên."""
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

def detect_esp32_port() -> str:
    ports = serial.tools.list_ports.comports()
    esp_ports = []
    for port_info in ports:
        device_info = " ".join((
            (port_info.description or "").lower(),
            (port_info.manufacturer or "").lower(),
            (port_info.product or "").lower(),
        ))
        if any(marker in device_info for marker in ("espressif", "cp210", "ch340", "ch341", "ch343")):
            esp_ports.append(port_info)
    if len(esp_ports) == 1:
        return esp_ports[0].device
    sys.exit(1)

# --- LUỒNG NỀN: ĐỌC SERIAL VÀ CHẠY WKNN ---
def serial_worker(port, baudrate, dataset_path, k_neighbors):
    global is_running
    print(f"[INFO] Khởi động luồng Serial ({port} @ {baudrate})...")
    try:
        ser = serial.Serial(port, baudrate, timeout=0.1)
    except Exception as e:
        print(f"[ERROR] Không thể mở Serial: {e}")
        is_running = False
        return

    dataset = load_dataset_auto(dataset_path)
    if not dataset:
        print("[ERROR] Dataset trống!")
        is_running = False
        return

    # Phần cứng đã xử lý EMA, Python nhận thẳng dữ liệu
    ema_filter = EMAFilter(alpha=1.0)
    
    while is_running:
        try:
            if ser.in_waiting:
                line = ser.readline().decode('utf-8', errors='ignore').strip()
                if not line or line.startswith("=") or line.startswith("[") or line.startswith("#"):
                    continue
                
                loc, rssi_map = parse_packet(line)
                if not rssi_map:
                    continue
                    
                smoothed_rssi = {bssid: ema_filter.update(bssid, val) for bssid, val in rssi_map.items()}

                predicted_room, confidence, neighbors, x_pred, y_pred = predict_wknn(
                    current_rssi=smoothed_rssi, dataset=dataset, k=k_neighbors
                )
                
                if x_pred is not None and y_pred is not None:
                    while not data_queue.empty():
                        try:
                            data_queue.get_nowait()
                        except queue.Empty:
                            break
                    data_queue.put((x_pred, y_pred, predicted_room, confidence))
            else:
                time.sleep(0.01)
        except Exception:
            is_running = False
            break
    ser.close()

# --- LỚP GIAO DIỆN TKINTER ĐỒNG BỘ THUẬT TOÁN ---
class PositioningApp:
    def __init__(self, root, dataset_path, port, baud, k_val):
        self.root = root
        self.root.title(f"Real-time IPS Map - Tkinter ({COLS} x {EXTRA_WIDTH_CM} cm)")
        
        self.canvas = tk.Canvas(root, width=TOTAL_WIDTH, height=TOTAL_HEIGHT, bg="white")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.particles, self.weights = pf_init(NUM_PARTICLES, BUILDING_WIDTH_M, BUILDING_HEIGHT_M)
        
        self.current_x = -10.0
        self.current_y = -10.0
        
        self.path_points = []
        self.path_line_ids = []  # Lưu danh sách các ID đoạn thẳng của quỹ đạo

        self.draw_grid()
        self.draw_access_points()

        self.user_point_id = self.canvas.create_oval(0, 0, 0, 0, fill="red", outline="black")
        self.text_id = self.canvas.create_text(0, 0, text="Đang chờ dữ liệu...", anchor=tk.S, fill="red", font=("Arial", 9, "bold"))

        self.t = threading.Thread(target=serial_worker, args=(port, baud, dataset_path, k_val))
        self.t.daemon = True
        self.t.start()

        self.update_gui()

    def draw_grid(self):
        for c in range(COLS + 1):
            x = c * CELL_SIZE
            self.canvas.create_line(x, 0, x, TOTAL_HEIGHT, fill="#d3d3d3")
        self.canvas.create_line(COLS * CELL_SIZE, 0, COLS * CELL_SIZE, TOTAL_HEIGHT, fill="red", width=2)
        self.canvas.create_line(TOTAL_WIDTH, 0, TOTAL_WIDTH, TOTAL_HEIGHT, fill="blue", width=2)
        for r in range(ROWS + 1):
            y = r * CELL_SIZE
            self.canvas.create_line(0, y, TOTAL_WIDTH, y, fill="#d3d3d3")

    def draw_access_points(self):
        for name, x_m, y_m in ACCESS_POINTS:
            px, py = self.m_to_pixel(x_m, y_m)
            size = 6
            points = [
                px, py - size,      
                px - size, py + size, 
                px + size, py + size  
            ]
            self.canvas.create_polygon(points, fill="#1d4ed8", outline="black")
            self.canvas.create_text(px, py + size + 4, text=name, fill="#1d4ed8", font=("Arial", 8, "bold"))

    def m_to_pixel(self, x_m, y_m):
        px = (x_m / BUILDING_WIDTH_M) * (COLS * CELL_SIZE)
        py = (y_m / BUILDING_HEIGHT_M) * TOTAL_HEIGHT  
        return px, py

    def update_gui(self):
        global is_running
        updated = False
        target_x, target_y, room_str, conf_val = None, None, "", 0.0

        while not data_queue.empty():
            try:
                target_x, target_y, room_str, conf_val = data_queue.get_nowait()
                updated = True
            except queue.Empty:
                break

        if updated and target_x is not None:
            if self.current_x == -10.0:
                self.current_x = target_x
                self.current_y = target_y
                self.particles[:, 0] = np.random.normal(target_x, 0.5, NUM_PARTICLES)
                self.particles[:, 1] = np.random.normal(target_y, 0.5, NUM_PARTICLES)
            else:
                # Giới hạn vận tốc di chuyển tối đa để tránh trôi trượt khi đứng yên
                max_step_m = 1.5 
                dist_jump = np.hypot(target_x - self.current_x, target_y - self.current_y)
                if dist_jump > max_step_m:
                    target_x = self.current_x + (target_x - self.current_x) * (max_step_m / dist_jump)
                    target_y = self.current_y + (target_y - self.current_y) * (max_step_m / dist_jump)

                self.particles = pf_predict(self.particles)
                self.weights = pf_update(self.particles, self.weights, target_x, target_y)
                self.current_x, self.current_y = pf_estimate(self.particles, self.weights)
                self.particles, self.weights = pf_resample(self.particles, self.weights)

            # --- VẼ QUỸ ĐẠO (ĐƯỜNG PATH) ---
            px, py = self.m_to_pixel(self.current_x, self.current_y)
            # Giảm độ nhạy xuống 1 pixel để vẽ đường nhạy hơn
            if not self.path_points or (abs(self.path_points[-1][0] - px) > 1.0 or abs(self.path_points[-1][1] - py) > 1.0):
                self.path_points.append((px, py))
                
                # Nối điểm cũ với điểm mới bằng một đoạn thẳng
                if len(self.path_points) > 1:
                    p1 = self.path_points[-2]
                    p2 = self.path_points[-1]
                    line_segment = self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill="#3b82f6", width=2)
                    self.path_line_ids.append(line_segment)

                # Giới hạn chiều dài đường vẽ (tối đa 100 điểm)
                if len(self.path_points) > 100:
                    self.path_points.pop(0)
                    if self.path_line_ids:
                        old_line = self.path_line_ids.pop(0)
                        self.canvas.delete(old_line)

        # --- CẬP NHẬT GIAO DIỆN HIỂN THỊ ĐIỂM ĐỎ ---
        if self.current_x != -10.0:
            px, py = self.m_to_pixel(self.current_x, self.current_y)
            self.canvas.coords(self.user_point_id, px - 6, py - 6, px + 6, py + 6)
            self.canvas.coords(self.text_id, px, py - 10)
            self.canvas.itemconfig(self.text_id, text=f"{room_str} ({conf_val:.1f}%)\n({self.current_x:.1f}m, {self.current_y:.1f}m)")

        if is_running:
            self.root.after(50, self.update_gui)
        else:
            self.root.quit()

def main():
    parser = argparse.ArgumentParser(description="Tkinter Real-time Positioning Map")
    parser.add_argument("--port", default=None, help="COM port của ESP32")
    parser.add_argument("--baud", default=115200, type=int, help="Baudrate")
    default_dataset = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "PC_Offline_Collector", "dataset_train.txt"
    ))
    parser.add_argument("--dataset", default=default_dataset, help="File dataset")
    parser.add_argument("--k", default=5, type=int, help="Số điểm K")
    args = parser.parse_args()

    if not os.path.isabs(args.dataset):
        args.dataset = os.path.abspath(os.path.join(os.path.dirname(__file__), args.dataset))

    port = args.port if args.port else detect_esp32_port()

    root = tk.Tk()
    app = PositioningApp(root, args.dataset, port, args.baud, args.k)
    
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    
    global is_running
    is_running = False

if __name__ == "__main__":
    main()