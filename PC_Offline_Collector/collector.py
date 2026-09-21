import json
import os
import serial
import serial.tools.list_ports
import time
import argparse
import sys
import statistics  
from collections import defaultdict

PARENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KNN_DIR    = os.path.join(PARENT_DIR, "PC_Online_KNN")
if KNN_DIR not in sys.path:
    sys.path.insert(0, KNN_DIR)

try:
    from knn_engine import normalize_bssid, TARGET_BSSIDS
except ImportError:
    def normalize_bssid(raw_bssid: str | None) -> str:
        return str(raw_bssid).strip().lower() if raw_bssid else ""
    TARGET_BSSIDS = []

DEFAULT_PORT       = None
DEFAULT_BAUD       = 115200
DEFAULT_OUTPUT     = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset_train.txt")
DEFAULT_OUTPUT_RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset_raw.txt")
DEFAULT_SAMPLES    = 20

CELL_SIZE_M = 0.3      
STEP_CELLS  = 4
MAX_COLS    = 52
MAX_ROWS    = 26

def parse_args():
    parser = argparse.ArgumentParser(description="Auto Grid WiFi Fingerprint Collector with Kalman & Median Aggregation")
    parser.add_argument("--port", default=DEFAULT_PORT, help="COM port của ESP32")
    parser.add_argument("--baud", default=DEFAULT_BAUD, type=int, help="Baud rate")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="File dataset huấn luyện đầu ra (.txt)")
    parser.add_argument("--output-raw", default=DEFAULT_OUTPUT_RAW, help="File dataset thô đầu ra (.txt)")
    parser.add_argument("--samples", default=DEFAULT_SAMPLES, type=int, help="Số mẫu thu thập mỗi điểm để lọc nhiễu")
    return parser.parse_args()

def parse_mesh_json(line: str) -> dict | None:
    line = line.strip()
    if not line or line.startswith("#") or not (line.startswith("{") and line.endswith("}")):
        return None
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    rssi_map = {}
    compact_rssi = data.get("r")
    if isinstance(compact_rssi, list) and TARGET_BSSIDS:
        for bssid, val in zip(TARGET_BSSIDS, compact_rssi):
            try:
                rssi_val = float(val)
                if rssi_val > -99.0:
                    rssi_map[normalize_bssid(bssid)] = rssi_val
            except (TypeError, ValueError):
                pass
        return rssi_map if rssi_map else None

    rssi_raw = data.get("rssi", {})
    if isinstance(rssi_raw, dict) and rssi_raw:
        for bssid, val in rssi_raw.items():
            norm = normalize_bssid(bssid)
            if norm:
                try:
                    rssi_val = float(val)
                    if rssi_val > -99.0:
                        rssi_map[norm] = rssi_val
                except (TypeError, ValueError):
                    pass
        return rssi_map if rssi_map else None
    return None

def generate_zigzag_grid_route():
    route = []
    cols = range(0, MAX_COLS + 1, STEP_CELLS)
    rows = range(0, MAX_ROWS + 1, STEP_CELLS)
    
    for r_idx, r in enumerate(rows):
        y_meters = round(r * CELL_SIZE_M, 2)
        current_cols = reversed(cols) if r_idx % 2 == 1 else cols
        for c in current_cols:
            x_meters = round(c * CELL_SIZE_M, 2)
            route.append((x_meters, y_meters, f"Cell_C{c}_R{r}"))
    return route


def kalman_filter_1d(measurements, Q=1e-4, R=0.1):
    """
    Lọc nhiễu mảng giá trị RSSI bằng Kalman 1 chiều.
    """
    if not measurements:
        return []
    
    x_est = measurements[0]  
    P = 1.0                  
    
    filtered_rssi = []
    for z in measurements:
        x_pred = x_est
        P_pred = P + Q
        
        K = P_pred / (P_pred + R)
        x_est = x_pred + K * (z - x_pred)
        P = (1 - K) * P_pred
        
        filtered_rssi.append(x_est)
        
    return filtered_rssi


def main():
    args = parse_args()
    
    ports = serial.tools.list_ports.comports()
    port = args.port
    if not port:
        for p in ports:
            if any(m in (p.description or "").lower() for m in ("espressif", "cp210", "ch340", "ch343")):
                port = p.device
                break
    if not port:
        print("[ERROR] Không tìm thấy ESP32 tự động. Hãy dùng --port COMx")
        sys.exit(1)

    try:
        ser = serial.Serial(port, args.baud, timeout=2)
        print(f"[OK] Đã kết nối thiết bị tại {port} @ {args.baud}")
    except Exception as e:
        print(f"[ERROR] Không mở được cổng {port}: {e}")
        sys.exit(1)

    route = generate_zigzag_grid_route()
    print(f"\n[INFO] Đã tạo lộ trình tự động gồm {len(route)} điểm lấy mẫu (Mỗi điểm gom {args.samples} mẫu).")
    print("---------------------------------------------------------------------")
    print(" HƯỚNG DẪN:")
    print(" - Nhấn ENTER để bắt đầu thu thập mẫu tại vị trí hiện tại.")
    print(" - Nhấn CTRL + C nếu gặp vật cản để BỎ QUA vị trí này và sang điểm tiếp theo.")
    print("---------------------------------------------------------------------")

    output_dir = os.path.dirname(os.path.abspath(args.output))
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    output_raw_dir = os.path.dirname(os.path.abspath(args.output_raw))
    if output_raw_dir:
        os.makedirs(output_raw_dir, exist_ok=True)

    try:
       
        with open(args.output, "a", encoding="utf-8") as f_train, open(args.output_raw, "a", encoding="utf-8") as f_raw:
            for idx, (x_val, y_val, toa_do) in enumerate(route, 1):
                print(f"\n>>> [ĐIỂM {idx}/{len(route)}] Di chuyển đến: X={x_val}m, Y={y_val}m ({toa_do})")
                
                try:
                    input("    -> Bấm ENTER khi đã sẵn sàng (hoặc CTRL+C để bỏ qua vị trí này)...")
                except KeyboardInterrupt:
                    print(f"\n    [SKIP] Bỏ qua điểm {toa_do} do có vật cản. Chuyển sang điểm kế tiếp!")
                    continue  

                ser.reset_input_buffer()
                collected_rssi = defaultdict(list)
                count = 0
                
                print(f"    [INFO] Đang thu thập {args.samples} mẫu liên tục...")

                try:
                    while count < args.samples:
                        raw = ser.readline()
                        if not raw:
                            continue
                        try:
                            line = raw.decode("utf-8", errors="ignore").strip()
                        except Exception:
                            continue
                        
                        rssi_map = parse_mesh_json(line)
                        if not rssi_map:
                            continue
                        
                        for bssid, rssi_val in rssi_map.items():
                            collected_rssi[bssid].append(rssi_val)
                        
                        count += 1
                        print(f"    [PROGRESS] Đã thu thập {count}/{args.samples} mẫu...", end="\r")
                    
                    print() 

                    if count > 0 and collected_rssi:
                        
                        kalman_filtered_rssi = {}
                        processed_rssi_map = {}

                        # XỬ LÝ DỮ LIỆU: Cho tất cả qua bộ lọc Kalman trước
                        for bssid, rssi_list in collected_rssi.items():
                            if rssi_list:
                                # 1. Lọc nhiễu bằng Kalman
                                smoothed_list = kalman_filter_1d(rssi_list, Q=1e-4, R=0.1)
                                
                                # Lưu mảng đã lọc Kalman (làm tròn 2 số thập phân cho gọn file)
                                kalman_filtered_rssi[bssid] = [round(val, 2) for val in smoothed_list]
                                
                                # 2. Tính trung vị từ mảng đã lọc Kalman
                                median_val = statistics.median(smoothed_list)
                                processed_rssi_map[bssid] = round(median_val, 2)

                        # GHI FILE RAW: Dữ liệu CÓ qua Kalman nhưng KHÔNG qua trung vị (vẫn là mảng/list)
                        raw_record = {
                            "room": toa_do,
                            "x": x_val,
                            "y": y_val,
                            "aps": kalman_filtered_rssi
                        }
                        f_raw.write(json.dumps(raw_record, ensure_ascii=False) + "\n")
                        f_raw.flush()

                        # GHI FILE TRAIN: Dữ liệu ĐÃ qua Kalman VÀ qua trung vị (chỉ còn 1 giá trị)
                        train_record = {
                            "room" : toa_do,
                            "x"    : x_val,
                            "y"    : y_val,
                            "aps"  : processed_rssi_map, 
                        }
                        f_train.write(json.dumps(train_record, ensure_ascii=False) + "\n")
                        f_train.flush()
                        
                        print(f"    [XONG] Đã ghi xong dữ liệu Raw(Kalman) và Train(Kalman+Median) cho điểm {toa_do}!")
                    else:
                        print(f"    [WARN] Không thu thập được dữ liệu hợp lệ tại điểm {toa_do}.")

                except KeyboardInterrupt:
                    print(f"\n    [SKIP] Hủy thu thập điểm {toa_do} giữa chừng. Chuyển sang điểm tiếp theo.")
                    continue  

    except SystemExit:
        pass
    finally:
        if ser.is_open:
            ser.close()
        print("\n[INFO] Đã đóng kết nối Serial. Quá trình thu thập hoàn tất.")

if __name__ == "__main__":
    main()