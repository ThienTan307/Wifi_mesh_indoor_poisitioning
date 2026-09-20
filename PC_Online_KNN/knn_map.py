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
from collections import defaultdict
from knn_engine import OnlineKalmanFilter  


online_kalman_filters = defaultdict(OnlineKalmanFilter)

from knn_engine import (
    parse_packet, load_dataset_auto, build_radio_map, predict_wknn, ParticleFilter
)

CELL_SIZE = 30
COLS = 52
ROWS = 26

EXTRA_WIDTH_CM = 9
EXTRA_WIDTH_PIXELS = int((EXTRA_WIDTH_CM / 2.54) * 96)

TOTAL_WIDTH = COLS * CELL_SIZE + EXTRA_WIDTH_PIXELS
TOTAL_HEIGHT = ROWS * CELL_SIZE

BUILDING_WIDTH_M = 52 * 0.3
BUILDING_HEIGHT_M = 26 * 0.3

ACCESS_POINTS = [
    ("AP-1", 12.90, 7.50),
    ("AP-4", 4.80,  0.00),
    ("AP-5", 13.20, 0.30),
    ("AP-6", 5.1, 7.80)
]

data_queue = queue.Queue(maxsize=1)
is_running = True
NUM_PARTICLES = 1000

# --- Tham số bộ lọc hạt (tinh chỉnh bằng mô phỏng: đi bộ ~1 m/s, ~1 gói/giây) ---
PF_POS_NOISE = 1.0        # nhiễu vị trí (m) sau 1 giây; tự co giãn theo sqrt(dt)
PF_SENSOR_STD = 1.5       # độ tin cậy phép đo WKNN (m). Trước đây 5.0 -> PF gần như không bám phép đo
MAX_SPEED_MPS = 3.0       # chặn bước nhảy phi thực tế của WKNN: tối đa MAX_SPEED_MPS * dt (m)
MIN_MOVE_THRESHOLD = 0.1  # vùng chết (m): nhảy nhỏ hơn thì coi như đứng yên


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
    print(f"[ERROR] Tìm thấy {len(esp_ports)} cổng ESP32 (cần đúng 1). Hãy chỉ định bằng --port COMx.")
    sys.exit(1)



def serial_worker(port, baudrate, radio_map, k_neighbors):
    global is_running
    print(f"[INFO] Khởi động luồng Serial ({port} @ {baudrate})...")
    try:
        ser = serial.Serial(port, baudrate, timeout=0.1)
    except Exception as e:
        print(f"[ERROR] Không thể mở Serial: {e}")
        is_running = False
        return

    line = ""
    while is_running:
        if ser.in_waiting:
            try:
                line = ser.readline().decode('utf-8', errors='ignore').strip()
                if not line or line.startswith("=") or line.startswith("[") or line.startswith("#"):
                    continue

                loc, raw_rssi_map = parse_packet(line)
                if not raw_rssi_map:
                    continue

           
                filtered_rssi_map = {}
                for bssid, raw_val in raw_rssi_map.items():
                    # Lọc qua Kalman filter tương ứng của BSSID này
                    smoothed_val = online_kalman_filters[bssid].update(float(raw_val))
                    filtered_rssi_map[bssid] = round(smoothed_val, 2)
            
                neighbors, x_pred, y_pred = predict_wknn(
                    current_rssi=filtered_rssi_map, dataset=radio_map, k=k_neighbors
                )

                if x_pred is not None and y_pred is not None:
                    while not data_queue.empty():
                        try:
                            data_queue.get_nowait()
                        except queue.Empty:
                            break
                    data_queue.put((x_pred, y_pred))
            except Exception as e:
                print(f"[WARN] Bỏ qua gói tin lỗi: {e} - Dữ liệu: {line}")
        else:
            time.sleep(0.01)

    ser.close()

# --- LỚP GIAO DIỆN TKINTER ---
class PositioningApp:
    def __init__(self, root, radio_map, port, baud, k_val):
        self.root = root
        self.root.title(f"Real-time IPS Map - Tkinter ({COLS} x {EXTRA_WIDTH_CM} cm)")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.radio_map = radio_map

        self.canvas = tk.Canvas(root, width=TOTAL_WIDTH, height=TOTAL_HEIGHT, bg="white")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.pf = ParticleFilter(NUM_PARTICLES, BUILDING_WIDTH_M, BUILDING_HEIGHT_M)

        self.current_x = -10.0
        self.current_y = -10.0
        self.last_update_ts = None

        self.path_points = []
        self.path_line_ids = []

        self.draw_grid()
        self.draw_radio_map()
        self.draw_access_points()

        # Chấm cam nhỏ: kết quả WKNN thô (trước PF), chấm đỏ: vị trí sau PF
        self.raw_point_id = self.canvas.create_oval(0, 0, 0, 0, fill="#f59e0b", outline="")
        self.user_point_id = self.canvas.create_oval(0, 0, 0, 0, fill="red", outline="black")
        self.text_id = self.canvas.create_text(0, 0, text="Đang chờ dữ liệu...", anchor=tk.S, fill="red", font=("Arial", 9, "bold"))

        self.t = threading.Thread(target=serial_worker, args=(port, baud, radio_map, k_val))
        self.t.daemon = True
        self.t.start()

        self.update_gui()

    def on_close(self):
        global is_running
        is_running = False
        self.root.destroy()

    def draw_grid(self):
        for c in range(COLS + 1):
            x = c * CELL_SIZE
            self.canvas.create_line(x, 0, x, TOTAL_HEIGHT, fill="#d3d3d3")
        self.canvas.create_line(COLS * CELL_SIZE, 0, COLS * CELL_SIZE, TOTAL_HEIGHT, fill="red", width=2)
        self.canvas.create_line(TOTAL_WIDTH, 0, TOTAL_WIDTH, TOTAL_HEIGHT, fill="blue", width=2)
        for r in range(ROWS + 1):
            y = r * CELL_SIZE
            self.canvas.create_line(0, y, TOTAL_WIDTH, y, fill="#d3d3d3")

    def draw_radio_map(self):
        """Vẽ từng fingerprint của radio map tại đúng tọa độ (x, y) của nó."""
        for fp in self.radio_map:
            px, py = self.m_to_pixel(fp["x"], fp["y"])
            self.canvas.create_rectangle(px - 3, py - 3, px + 3, py + 3, fill="#16a34a", outline="")
            n = fp.get("n_samples", 1)
            if n > 1:
                self.canvas.create_text(px + 10, py - 8, text=f"x{n}", fill="#16a34a", font=("Arial", 7))
        self.canvas.create_text(6, 6, anchor=tk.NW, fill="#374151", font=("Arial", 8),
                                text="■ fingerprint (radio map)   ● cam: WKNN thô   ● đỏ: sau bộ lọc hạt")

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
        target_x, target_y = None, None

        while not data_queue.empty():
            try:
                target_x, target_y = data_queue.get_nowait()
                updated = True
            except queue.Empty:
                break

        if updated and target_x is not None:
            now = time.monotonic()
            raw_x, raw_y = target_x, target_y

            if self.current_x == -10.0:
                self.current_x = target_x
                self.current_y = target_y
                self.pf.reset_around(target_x, target_y)
            else:
                dt = min(max(now - (self.last_update_ts or now), 0.2), 3.0)
                max_step = MAX_SPEED_MPS * dt
                dist_jump = np.hypot(target_x - self.current_x, target_y - self.current_y)

                if dist_jump < MIN_MOVE_THRESHOLD:
                    # [FIX] trước đây chỉ gán lại y, x vẫn nhảy
                    target_x, target_y = self.current_x, self.current_y
                elif dist_jump > max_step:
                    target_x = self.current_x + (target_x - self.current_x) * (max_step / dist_jump)
                    target_y = self.current_y + (target_y - self.current_y) * (max_step / dist_jump)

                self.pf.predict(std_pos=PF_POS_NOISE * np.sqrt(dt))
                self.pf.update(target_x, target_y, sensor_std=PF_SENSOR_STD)
                self.current_x, self.current_y = self.pf.estimate()
                self.pf.resample()

            self.last_update_ts = now

            rpx, rpy = self.m_to_pixel(raw_x, raw_y)
            self.canvas.coords(self.raw_point_id, rpx - 3, rpy - 3, rpx + 3, rpy + 3)

            px, py = self.m_to_pixel(self.current_x, self.current_y)
            if not self.path_points or (abs(self.path_points[-1][0] - px) > 1.0 or abs(self.path_points[-1][1] - py) > 1.0):
                self.path_points.append((px, py))

                if len(self.path_points) > 1:
                    p1 = self.path_points[-2]
                    p2 = self.path_points[-1]
                    line_segment = self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill="#3b82f6", width=2)
                    self.path_line_ids.append(line_segment)

                if len(self.path_points) > 100:
                    self.path_points.pop(0)
                    if self.path_line_ids:
                        old_line = self.path_line_ids.pop(0)
                        self.canvas.delete(old_line)

        if self.current_x != -10.0:
            px, py = self.m_to_pixel(self.current_x, self.current_y)
            self.canvas.coords(self.user_point_id, px - 6, py - 6, px + 6, py + 6)
            self.canvas.coords(self.text_id, px, py - 10)
            self.canvas.itemconfig(self.text_id, text=f"WKNN + PF Filter\n({self.current_x:.2f}m, {self.current_y:.2f}m)")

        if is_running:
            self.root.after(50, self.update_gui)
        else:
            self.root.quit()


def main():
    global is_running
    parser = argparse.ArgumentParser(description="Tkinter Real-time Positioning Map")
    parser.add_argument("--port", default=None, help="COM port của ESP32")
    parser.add_argument("--baud", default=115200, type=int, help="Baudrate")
    default_dataset = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "PC_Offline_Collector", "dataset_train.txt"
    ))
    parser.add_argument("--dataset", default=default_dataset, help="File dataset")
    parser.add_argument("--k", default=5, type=int, help="Số điểm K")
    parser.add_argument("--keep-legacy", action="store_true",
                        help="Giữ cả các bản ghi cũ chứa AP ngoài TARGET_BSSIDS (mặc định: loại bỏ)")
    args = parser.parse_args()

    if not os.path.isabs(args.dataset):
        args.dataset = os.path.abspath(os.path.join(os.path.dirname(__file__), args.dataset))

    # Nạp dataset và dựng radio map TRƯỚC khi mở cổng Serial / cửa sổ
    raw_dataset = load_dataset_auto(args.dataset)
    radio_map = build_radio_map(raw_dataset, drop_legacy=not args.keep_legacy)
    if not radio_map:
        print(f"[ERROR] Radio map trống. Kiểm tra file dataset: {args.dataset}")
        sys.exit(1)

    port = args.port if args.port else detect_esp32_port()

    root = tk.Tk()
    app = PositioningApp(root, radio_map, port, args.baud, args.k)

    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass

    is_running = False


if __name__ == "__main__":
    main()