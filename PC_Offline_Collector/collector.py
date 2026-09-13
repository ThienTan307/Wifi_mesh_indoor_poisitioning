import json
import os
import serial
import serial.tools.list_ports
import time
import argparse
import sys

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

DEFAULT_PORT    = None
DEFAULT_BAUD    = 115200
DEFAULT_OUTPUT  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset_train.txt")
DEFAULT_SAMPLES = 50

# Cấu hình bước nhảy lưới thu thập (Ví dụ: cách nhau 4 ô)
CELL_SIZE_M = 0.3      
STEP_CELLS  = 4        
MAX_COLS    = 52
MAX_ROWS    = 26

def parse_args():
    parser = argparse.ArgumentParser(description="Auto Grid WiFi Fingerprint Collector with Skip Feature")
    parser.add_argument("--port", default=DEFAULT_PORT, help="COM port của ESP32")
    parser.add_argument("--baud", default=DEFAULT_BAUD, type=int, help="Baud rate")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="File dataset đầu ra")
    parser.add_argument("--samples", default=DEFAULT_SAMPLES, type=int, help="Số mẫu mỗi điểm")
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
    print(f"\n[INFO] Đã tạo lộ trình tự động gồm {len(route)} điểm lấy mẫu (Zic-zac grid).")
    print("---------------------------------------------------------------------")
    print(" HƯỚNG DẪN:")
    print(" - Nhấn ENTER để bắt đầu thu thập mẫu tại vị trí hiện tại.")
    print(" - Nhấn CTRL + C nếu gặp vật cản để BỎ QUA vị trí này và sang điểm tiếp theo.")
    print("---------------------------------------------------------------------")

    output_dir = os.path.dirname(os.path.abspath(args.output))
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    try:
        with open(args.output, "a", encoding="utf-8") as f:
            for idx, (x_val, y_val, room_name) in enumerate(route, 1):
                print(f"\n>>> [ĐIỂM {idx}/{len(route)}] Di chuyển đến: X={x_val}m, Y={y_val}m ({room_name})")
                
                try:
                    input("    -> Bấm ENTER khi đã sẵn sàng (hoặc CTRL+C để bỏ qua vị trí này)...")
                except KeyboardInterrupt:
                    print(f"\n    [SKIP] Bỏ qua điểm {room_name} do có vật cản. Chuyển sang điểm kế tiếp!")
                    continue  # Nhảy ngay sang vòng lặp tiếp theo của route

                ser.reset_input_buffer()
                count = 0
                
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
                        
                        record = {
                            "room" : room_name,
                            "x"    : x_val,
                            "y"    : y_val,
                            "floor": 1,
                            "aps"  : rssi_map,
                        }
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                        f.flush()
                        count += 1
                        print(f"    [PROGRESS] Đã lưu {count}/{args.samples} mẫu...", end="\r")
                    
                    print(f"\n    [XONG] Hoàn thành điểm {room_name}!")

                except KeyboardInterrupt:
                    # Nếu đang thu mẫu mà vướng vật cản/muốn dừng giữa chừng điểm này
                    print(f"\n    [SKIP] Hủy thu thập điểm {room_name} do vướng vật cản. Chuyển sang điểm tiếp theo.")
                    continue  

    except SystemExit:
        pass
    finally:
        if ser.is_open:
            ser.close()
        print("\n[INFO] Đã đóng kết nối Serial. Quá trình thu thập kết thúc.")

if __name__ == "__main__":
    main()