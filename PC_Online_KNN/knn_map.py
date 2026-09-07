import serial
import serial.tools.list_ports
import time
import threading
import argparse
import sys
import os
import queue
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import matplotlib.animation as animation

from knn_engine import EMAFilter, parse_packet, load_dataset_auto, predict_wknn

data_queue = queue.Queue()

ROOMS = [
    (0, -2.0, 50.4, 2.0, "Hành lang"),
    (0, 0, 7.36 , 8.22 , "I301"),
    (7.44, 0 , 3.53, 8.22,  "Cầu thang"),
    (11.05, 0, 3.75, 8.22, "I302"),
    (14.88, 0, 3.75, 8.22, "I303"),
    (18.71, 0, 7.91, 8.22, "I304"),
    (26.70, 0, 7.91, 8.22, "I305"),                           
    (34.69, 0, 3.53, 8.22,  "Cầu thang"),
    (38.30, 0, 8.07, 8.22, "I306"),
    (46.45, 0, 3.95, 8.22, "WC")
]
BUILDING_WIDTH = 50
BUILDING_HEIGHT = 8.22

ACCESS_POINTS = [
    ("AP-1", 1.20, 4.50),
    ("AP-2", 11.40, 5.45),
    ("AP-3", 15.25, 7.55),
    ("AP-4", 28.20, 0.20),
    ("AP-5", 21.00, 0.90),
    ("AP-6", 40.00, 2.00)
]



current_x = -10.0 
current_y = -10.0
target_x = -10.0
target_y = -10.0
current_room = "Đang chờ dữ liệu..."
is_running = True


path_x = []
path_y = []
MAX_PATH_LENGTH = 100  


def detect_esp32_port() -> str:
    """Tu dong tim COM cua ESP32 dang ket noi voi may tinh."""
    ports = serial.tools.list_ports.comports()
    esp_ports = []

    for port_info in ports:
        device_info = " ".join((
            (port_info.description or "").lower(),
            (port_info.manufacturer or "").lower(),
            (port_info.product or "").lower(),
        ))
        if any(marker in device_info for marker in (
            "espressif", "cp210", "ch340", "ch341", "ch343"
        )):
            esp_ports.append(port_info)

    if len(esp_ports) == 1:
        selected = esp_ports[0]
        print(f"[AUTO] Da tim thay ESP32 tai {selected.device}: {selected.description}")
        return selected.device

    if len(esp_ports) > 1:
        print("[ERROR] Tim thay nhieu thiet bi ESP32. Hay chi dinh --port COMx:")
        for port_info in esp_ports:
            print(f"   - {port_info.device}: {port_info.description}")
    else:
        print("[ERROR] Khong tu dong tim thay ESP32 qua USB.")
        for port_info in ports:
            print(f"   - {port_info.device}: {port_info.description}")
    sys.exit(1)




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

    # [FIX CỰC KỲ QUAN TRỌNG] LOẠI BỎ LỌC EMA KÉP
    # Toán học của EMA: new = alpha * current + (1 - alpha) * old.
    # Nếu alpha = 0.15 (bản cũ), 85% giá trị cũ được giữ lại -> mất 20 giây mới phản ứng!
    # Vì Tag đã lọc EMA rất tốt ở firmware, PC sẽ nhận thẳng kết quả (alpha=1.0) để đảm bảo Realtime.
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
            
    ser.close()
    is_running = False


def plot_floor_plan(ax):
    for x, y, w, h, name in ROOMS:
        ax.add_patch(patches.Rectangle((x, y), w, h, linewidth=1.5,
                                       edgecolor="black", facecolor="#f5f5f5", zorder=2))
        ax.text(x + w / 2, y + h / 2, name, ha="center", va="center",
                 fontsize=9, color="#999999", zorder=4)
        
        # Vẽ các chấm lưới ảo (Grid points) như code cũ
        step = 0.3
        gx = np.arange(x + step/2, x + w, step)
        gy = np.arange(y + step/2, y + h, step)
        xx, yy = np.meshgrid(gx, gy)
        ax.plot(xx, yy, marker='.', color="#a0aec0", markersize=2, linestyle='None', zorder=3)

def plot_access_points(ax):
    for name, x, y in ACCESS_POINTS:
        ax.plot(x, y, marker="^", markersize=10, color="#1d4ed8",
                 markeredgecolor="black", zorder=4)

def update_plot(frame, point_obj, text_obj, path_obj):
    """Hàm này được FuncAnimation gọi liên tục để vẽ lại bản đồ"""
    global current_x, current_y, target_x, target_y, current_room, path_x, path_y
    
    updated = False
    # Lấy tất cả dữ liệu mới nhất từ queue
    while not data_queue.empty():
        try:
            x, y, room, conf = data_queue.get_nowait()
            target_x = x
            target_y = y
            current_room = f"{room} ({conf:.1f}%)"
            updated = True
        except queue.Empty:
            break
            
    # Áp dụng thuật toán hồi lưu tuyến tính (Linear Interpolation / Lerp)
    if target_x != -10.0 and target_y != -10.0:
        if current_x == -10.0 and current_y == -10.0:
            # Lần đầu có dữ liệu -> dịch chuyển ngay lập tức
            current_x = target_x
            current_y = target_y
        else:
            # [FIX] Tăng tốc độ dịch chuyển mượt trên bản đồ GUI
            # Animation interval = 50ms, alpha_smooth = 0.5 nghĩa là di chuyển 50% quãng đường mỗi 50ms
            # -> Về đích chỉ trong ~2-3 frame (100-150ms). Rất nhanh và mượt.
            alpha_smooth = 0.5
            current_x += (target_x - current_x) * alpha_smooth
            current_y += (target_y - current_y) * alpha_smooth
            
        # Chỉ lưu điểm vào đường đi nếu nó di chuyển một khoảng nhất định
        if len(path_x) == 0 or (abs(path_x[-1] - current_x) > 0.02 or abs(path_y[-1] - current_y) > 0.02):
            path_x.append(current_x)
            path_y.append(current_y)
            if len(path_x) > MAX_PATH_LENGTH:
                path_x.pop(0)
                path_y.pop(0)
        updated = True
            
    if updated or len(path_x) > 0:
        path_obj.set_data(path_x, path_y)
        point_obj.set_data([current_x], [current_y])
        text_obj.set_position((current_x, current_y + 0.4))
        text_obj.set_text(f"{current_room}\n({current_x:.1f}, {current_y:.1f})")
    
    return path_obj, point_obj, text_obj

def main():
    global is_running
    
    parser = argparse.ArgumentParser(description="WiFi Real-time Positioning Map")
    parser.add_argument("--port", default=None, help="COM cua ESP32 (bo trong de tu dong tim)")
    parser.add_argument("--baud", default=115200, type=int, help="Baudrate")
    parser.add_argument("--dataset", default="../PC_Offline_Collector/dataset_train.txt", help="File dataset")
    parser.add_argument("--k", default=5, type=int, help="Số điểm K")
    parser.add_argument("--alpha", default=0.3, type=float, help="Lọc EMA")
    args = parser.parse_args()

    if args.port is None:
        args.port = detect_esp32_port()

    # 1. Khởi động luồng lấy dữ liệu ngầm (Serial)
    t = threading.Thread(target=serial_worker, args=(args.port, args.baud, args.dataset, args.k, args.alpha))
    
    t.daemon = True
    t.start()

    time.sleep(1) 
    if not is_running:
        print("Không thể khởi động do lỗi Serial hoặc Dataset.")
        sys.exit(1)

    
    fig, ax = plt.subplots(figsize=(15, 4))
    
    plot_floor_plan(ax)
    plot_access_points(ax)


    path_line, = ax.plot([], [], '-', color='#3b82f6', linewidth=2.5, alpha=0.6, zorder=9)

  
    user_point, = ax.plot([], [], 'ro', markersize=10, markeredgecolor='black', zorder=10)
    user_text = ax.text(0, 0, '', ha='center', va='bottom', fontsize=9, 
                        color='red', fontweight='bold', zorder=11,
                        bbox=dict(facecolor='white', alpha=0.8, edgecolor='none', pad=1))

    ax.set_xlim(-1, BUILDING_WIDTH + 1)
    ax.set_ylim(-3, BUILDING_HEIGHT + 1)
    ax.set_aspect("equal")
    ax.set_title("Bản đồ Mặt bằng và Điểm khảo sát (Grid Map)")
    ax.grid(True, linestyle=":", linewidth=0.4, alpha=0.4)


    ani = animation.FuncAnimation(fig, update_plot, fargs=(user_point, user_text, path_line), 
                                  interval=50, blit=True, cache_frame_data=False)

    plt.tight_layout()
    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    
    print("\n[INFO] Đang đóng hệ thống...")
    is_running = False
    t.join(timeout=2)

if __name__ == "__main__":
    main()