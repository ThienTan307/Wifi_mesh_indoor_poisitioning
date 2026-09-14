import serial
import serial.tools.list_ports
import time
import threading
import argparse
import sys
import os
import queue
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

def detect_esp32_port() -> str:
    """Tự động tìm COM của ESP32 đang kết nối với máy tính."""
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
        selected = esp_ports[0]
        print(f"[AUTO] Đã tìm thấy ESP32 tại {selected.device}: {selected.description}")
        return selected.device

    if len(esp_ports) > 1:
        print("[ERROR] Tìm thấy nhiều thiết bị ESP32. Hãy chỉ định --port COMx:")
        for port_info in esp_ports:
            print(f"   - {port_info.device}: {port_info.description}")
    else:
        print("[ERROR] Không tự động tìm thấy ESP32 qua USB.")
        for port_info in ports:
            print(f"   - {port_info.device}: {port_info.description}")
    sys.exit(1)


# --- LUỒNG NỀN: ĐỌC SERIAL VÀ CHẠY WKNN ---
def serial_worker(port, baudrate, dataset_path, k_neighbors, alpha):
    global is_running
    print(f"[INFO] Khởi động luồng lấy dữ liệu qua Serial ({port} @ {baudrate})...")
    try:
        ser = serial.Serial(port, baudrate, timeout=0.1)
    except Exception as e:
        print(f"[ERROR] Không thể mở Serial port {port}: {e}")
        is_running = False
        return

    print(f"[INFO] Đang nạp dataset từ '{dataset_path}'...")
    dataset = load_dataset_auto(dataset_path)
    if not dataset:
        print(f"[ERROR] Không có dữ liệu trong dataset!")
        is_running = False
        return

    pc_ema_alpha = 1.0
    ema_filter = EMAFilter(alpha=pc_ema_alpha)
    print(f"[INFO] PC EMA bypass (alpha={pc_ema_alpha:.2f}) - Tin tưởng hoàn toàn data từ Tag")
    
    while is_running:
        try:
            if ser.in_waiting:
                line = ser.readline().decode('utf-8', errors='ignore').strip()
                if not line:
                    continue
                
                # Bỏ qua các dòng debug của ESP32
                if line.startswith("=") or line.startswith("[") or line.startswith("mac:") or line.startswith("#"):
                    continue
                
                loc, rssi_map = parse_packet(line)
                if not rssi_map:
                    continue
                    
                # Áp dụng bộ lọc EMA
                smoothed_rssi = {}
                for bssid, rssi_val in rssi_map.items():
                    smoothed_rssi[bssid] = ema_filter.update(bssid, rssi_val)

                # Dự đoán
                predicted_room, confidence, neighbors, x_pred, y_pred = predict_wknn(
                    current_rssi=smoothed_rssi,
                    dataset=dataset,
                    k=k_neighbors
                )
                
                if x_pred is not None and y_pred is not None:
                    # Gửi vào queue cho UI
                    while not data_queue.empty():
                        try:
                            data_queue.get_nowait()
                        except queue.Empty:
                            break
                    data_queue.put((x_pred, y_pred, predicted_room, confidence))
                    print(f"[SERIAL] Phòng: {predicted_room:20s} | Vị trí: X={x_pred:6.2f}m | Y={y_pred:6.2f}m | Độ tin cậy: {confidence:5.1f}%")
                else:
                    print(f"[SERIAL] Phòng: {predicted_room:20s} | Độ tin cậy: {confidence:5.1f}% (Chưa có tọa độ X/Y)")
                    
            else:
                time.sleep(0.01)
                
        except serial.SerialException:
            print("\n[ERROR] Mất kết nối Serial.")
            is_running = False
            break
        except Exception as e:
            print(f"\n[ERROR] Lỗi luồng Serial: {e}")
            is_running = False
            break
            
    if 'ser' in locals() and ser.is_open:
        ser.close()
    is_running = False


# --- LỚP GIAO DIỆN TKINTER ĐỒNG BỘ THUẬT TOÁN (SỬ DỤNG NỘI SUY TUYẾN TÍNH) ---
class PositioningApp:
    def __init__(self, root, dataset_path, port, baud, k_val, alpha_val):
        self.root = root
        self.root.title(f"Real-time IPS Map - Tkinter ({COLS} x {EXTRA_WIDTH_CM} cm)")
        
        self.canvas = tk.Canvas(root, width=TOTAL_WIDTH, height=TOTAL_HEIGHT, bg="white")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # Trạng thái vị trí hiện tại và mục tiêu (Cho Lerp)
        self.current_x = -10.0
        self.current_y = -10.0
        self.target_x = -10.0
        self.target_y = -10.0
        self.current_room = "Đang chờ dữ liệu..."
        self.conf_val = 0.0
        
        self.path_points = []
        self.path_line_ids = []
        self.MAX_PATH_LENGTH = 100

        self.draw_grid()
        self.draw_access_points()

        self.user_point_id = self.canvas.create_oval(0, 0, 0, 0, fill="red", outline="black")
        self.text_id = self.canvas.create_text(0, 0, text=self.current_room, anchor=tk.S, fill="red", font=("Arial", 9, "bold"))

        # Khởi động luồng đọc Serial
        self.t = threading.Thread(target=serial_worker, args=(port, baud, dataset_path, k_val, alpha_val))
        self.t.daemon = True
        self.t.start()

        # Bắt đầu vòng lặp vẽ UI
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
        """Hàm này thay thế cho FuncAnimation và update_plot, được gọi liên tục bởi Tkinter."""
        global is_running
        
        # 1. Lấy dữ liệu mới nhất từ Queue
        while not data_queue.empty():
            try:
                x, y, room, conf = data_queue.get_nowait()
                self.target_x = x
                self.target_y = y
                self.current_room = room
                self.conf_val = conf
            except queue.Empty:
                break

        # 2. Áp dụng thuật toán nội suy tuyến tính (Lerp)
        if self.target_x != -10.0 and self.target_y != -10.0:
            if self.current_x == -10.0 and self.current_y == -10.0:
                # Lần đầu có dữ liệu -> Dịch chuyển điểm ngay lập tức
                self.current_x = self.target_x
                self.current_y = self.target_y
            else:
                # Di chuyển mượt trên bản đồ (50% quãng đường mỗi khung hình)
                alpha_smooth = 0.5
                self.current_x += (self.target_x - self.current_x) * alpha_smooth
                self.current_y += (self.target_y - self.current_y) * alpha_smooth

            # Đổi tọa độ thực (m) sang pixel
            px, py = self.m_to_pixel(self.current_x, self.current_y)

            # --- VẼ QUỸ ĐẠO (ĐƯỜNG PATH) ---
            # Chỉ lưu điểm vào đường đi nếu thay đổi quá 1 pixel
            if not self.path_points or (abs(self.path_points[-1][0] - px) > 1.0 or abs(self.path_points[-1][1] - py) > 1.0):
                self.path_points.append((px, py))
                
                # Vẽ nối đuôi
                if len(self.path_points) > 1:
                    p1 = self.path_points[-2]
                    p2 = self.path_points[-1]
                    line_segment = self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill="#3b82f6", width=2)
                    self.path_line_ids.append(line_segment)

                # Giới hạn số lượng điểm vẽ
                if len(self.path_points) > self.MAX_PATH_LENGTH:
                    self.path_points.pop(0)
                    if self.path_line_ids:
                        old_line = self.path_line_ids.pop(0)
                        self.canvas.delete(old_line)

            # --- CẬP NHẬT GIAO DIỆN HIỂN THỊ ĐIỂM ĐỎ ---
            self.canvas.coords(self.user_point_id, px - 6, py - 6, px + 6, py + 6)
            self.canvas.coords(self.text_id, px, py - 10)
            self.canvas.itemconfig(self.text_id, text=f"{self.current_room} ({self.conf_val:.1f}%)\n({self.current_x:.1f}m, {self.current_y:.1f}m)")

        # Lặp lại sau mỗi 50ms (~20 FPS)
        if is_running:
            self.root.after(50, self.update_gui)
        else:
            self.root.quit()


def main():
    global is_running
    
    parser = argparse.ArgumentParser(description="WiFi Real-time Positioning Map (Tkinter)")
    parser.add_argument("--port", default=None, help="COM cua ESP32 (bo trong de tu dong tim)")
    parser.add_argument("--baud", default=115200, type=int, help="Baudrate")
    parser.add_argument("--dataset", default="../PC_Offline_Collector/dataset_train.txt", help="File dataset")
    parser.add_argument("--k", default=5, type=int, help="Số điểm K")
    parser.add_argument("--alpha", default=0.3, type=float, help="Lọc EMA")
    args = parser.parse_args()

    if args.port is None:
        args.port = detect_esp32_port()

    # Chuẩn hóa đường dẫn tuyệt đối cho file dataset
    if not os.path.isabs(args.dataset):
        args.dataset = os.path.abspath(os.path.join(os.path.dirname(__file__), args.dataset))

    # Khởi tạo Giao diện Tkinter
    root = tk.Tk()
    
    # Hàm xử lý khi user bấm nút "X" để tắt cửa sổ
    def on_closing():
        global is_running
        is_running = False
        print("\n[INFO] Đang đóng hệ thống...")
        root.destroy()
        
    root.protocol("WM_DELETE_WINDOW", on_closing)

    # Khởi động Ứng dụng
    app = PositioningApp(root, args.dataset, args.port, args.baud, args.k, args.alpha)
    
    try:
        # Vòng lặp chính của GUI (Nó sẽ tự block chương trình tại đây)
        root.mainloop()
    except KeyboardInterrupt:
        is_running = False
        print("\n[INFO] Tắt bằng phím (Ctrl+C)...")

if __name__ == "__main__":
    main()