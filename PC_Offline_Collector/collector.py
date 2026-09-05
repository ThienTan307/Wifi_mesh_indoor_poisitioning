"""
collector.py - WiFi Fingerprint Data Collector (Mesh Architecture)
-------------------------------------------------------------------
Thu thap du lieu RSSI Fingerprint cho offline training.

Luong du lieu (Offline Collection Mode):
  [ESP32_Mesh_Tag] --(USB Serial)--> [collector.py] --> dataset_train.txt

QUAN TRONG: Collector ket noi truc tiep vao con Tag (cam cap USB vao Tag),
            KHONG qua Mesh Gateway. Tag se gui JSON ra Serial khi chay.

Format JSON nhan tu Tag:
  {"tag_id": "TAG_01", "rssi": {"aa:bb:cc:dd:ee:ff": -45.0, ...}}

Format luu vao dataset_train.txt (JSONL - 1 dong = 1 mau):
  {"room": "PHONG_HOC_I303", "x": 2.5, "y": 1.8, "floor": 3,
   "aps": {"aa:bb:cc:dd:ee:ff": -45.0, ...}}

Cach chay:
  python collector.py --port COM19 --samples 500

Tham so:
  --port     COM port ket noi voi ESP32_Mesh_Tag (vi du: COM19)
  --baud     Baud rate (mac dinh: 115200)
  --output   File dataset dau ra (mac dinh: dataset_train.txt)
  --samples  So mau can thu thap cho moi vi tri (mac dinh: 500)
"""

import json
import os
import serial
import serial.tools.list_ports
import time
import argparse
import sys

# -- Import knn_engine de su dung ham normalize_bssid --
PARENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KNN_DIR    = os.path.join(PARENT_DIR, "PC_Online_KNN")
if KNN_DIR not in sys.path:
    sys.path.insert(0, KNN_DIR)

try:
    from knn_engine import normalize_bssid
except ImportError:
    # Fallback neu khong import duoc knn_engine
    def normalize_bssid(raw_bssid: str | None) -> str:
        return str(raw_bssid).strip().lower() if raw_bssid else ""

# ── Cau hinh mac dinh ──────────────────────────────────────────────────────────
DEFAULT_PORT    = None
DEFAULT_BAUD    = 115200
DEFAULT_OUTPUT  = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "dataset_train.txt")
DEFAULT_SAMPLES = 500


def parse_args():
    parser = argparse.ArgumentParser(
        description="WiFi Fingerprint Data Collector (ESP32 Mesh Tag via Serial)"
    )
    parser.add_argument("--port",    default=DEFAULT_PORT,
                        help="COM port cua ESP32_Mesh_Tag (bo trong de tu dong tim ESP32)")
    parser.add_argument("--baud",    default=DEFAULT_BAUD, type=int,
                        help=f"Baud rate UART (mac dinh: {DEFAULT_BAUD})")
    parser.add_argument("--output",  default=DEFAULT_OUTPUT,
                        help=f"File dataset dau ra (mac dinh: {DEFAULT_OUTPUT})")
    parser.add_argument("--samples", default=DEFAULT_SAMPLES, type=int,
                        help=f"So mau thu thap cho moi vi tri (mac dinh: {DEFAULT_SAMPLES})")
    return parser.parse_args()


def list_available_ports():
    """In danh sach COM port hien co de nguoi dung chon."""
    ports = serial.tools.list_ports.comports()
    if not ports:
        print("[INFO] Khong tim thay COM port nao tren may tinh.")
        return
    print("[INFO] Danh sach COM port hien co:")
    for p in ports:
        print(f"   - {p.device}: {p.description}")


def detect_esp32_port() -> str:
    """Tu dong tim COM cua ESP32 dang ket noi voi may tinh."""
    ports = serial.tools.list_ports.comports()
    esp_ports = []

    for port_info in ports:
        description = (port_info.description or "").lower()
        manufacturer = (port_info.manufacturer or "").lower()
        product = (port_info.product or "").lower()
        device_info = " ".join((description, manufacturer, product))

        if any(marker in device_info for marker in ("espressif", "cp210", "ch340", "ch341", "ch343")):
            esp_ports.append(port_info)

    if len(esp_ports) == 1:
        selected = esp_ports[0]
        print(f"[AUTO] Da tim thay ESP32 tai {selected.device}: {selected.description}")
        return selected.device

    if len(esp_ports) > 1:
        print("[ERROR] Tim thay nhieu thiet bi ESP32. Hay chi dinh --port COMx:")
        for port_info in esp_ports:
            print(f"   - {port_info.device}: {port_info.description}")
        sys.exit(1)

    print("[ERROR] Khong tu dong tim thay ESP32 qua USB.")
    list_available_ports()
    print("[INFO] Co the chi dinh thu cong: --port COMx")
    sys.exit(1)


def parse_mesh_json(line: str) -> dict | None:
    """
    Parse 1 dong JSON nhan tu ESP32_Mesh_Tag.

    Format mong doi:
        {"tag_id": "TAG_01", "rssi": {"aa:bb:..":-45.0, ...}}

    Tra ve:
        dict rssi_map {bssid_norm: rssi_float}
        None neu dong khong hop le hoac khong co RSSI
    """
    line = line.strip()

    # Bo qua comment va dong trong
    if not line or line.startswith("#"):
        return None

    # Phai la JSON object
    if not (line.startswith("{") and line.endswith("}")):
        return None

    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    # Lay truong "rssi" - dict BSSID -> RSSI
    rssi_raw = data.get("rssi", {})
    if not isinstance(rssi_raw, dict) or not rssi_raw:
        return None

    # Normalize BSSID keys ve dinh dang chuan
    rssi_map = {}
    for bssid, val in rssi_raw.items():
        norm = normalize_bssid(bssid)
        if norm:
            try:
                rssi_map[norm] = float(val)
            except (TypeError, ValueError):
                pass

    return rssi_map if rssi_map else None


def collect_data(port: str, baud: int, output_file: str,
                 num_samples: int, room_name: str,
                 x: float, y: float, floor: int) -> None:
    """
    Mo Serial, doc JSON tu Tag, luu Fingerprint vao dataset.

    Args:
        port        : COM port cua ESP32_Mesh_Tag
        baud        : Baud rate
        output_file : File dataset dau ra (.txt, JSONL format)
        num_samples : So mau can thu thap
        room_name   : Ten phong/vi tri (dung lam label)
        x           : Toa do X thuc te (met)
        y           : Toa do Y thuc te (met)
        floor       : Tang nha (so nguyen)
    """
    if not room_name:
        print("[ERROR] Ten phong khong duoc de trong.")
        sys.exit(1)

    try:
        x_val    = float(x)
        y_val    = float(y)
        floor_val = int(floor)
    except (TypeError, ValueError):
        print("[ERROR] X, Y va floor phai la so hop le.")
        sys.exit(1)

    print(f"\n{'='*55}")
    print(f"  THU THAP DU LIEU FINGERPRINT")
    print(f"  Phong : {room_name}")
    print(f"  Vi tri: x={x_val}m, y={y_val}m, tang={floor_val}")
    print(f"  Mau   : {num_samples} mau")
    print(f"  Port  : {port} @ {baud} baud")
    print(f"  File  : {output_file}")
    print(f"{'='*55}")
    print("  Nhan Ctrl+C de dung som.\n")

    count         = 0
    dropped_count = 0

    try:
        ser = serial.Serial(port, baud, timeout=2)
        print(f"[OK] Mo thanh cong cong {port}.")
    except serial.SerialException as e:
        print(f"[ERROR] Khong mo duoc cong {port}: {e}")
        list_available_ports()
        sys.exit(1)

    try:
        ser.reset_input_buffer()  # Xoa buffer cu truoc khi bat dau

        output_dir = os.path.dirname(os.path.abspath(output_file))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        with open(output_file, "a", encoding="utf-8") as f:
            while count < num_samples:
                try:
                    raw = ser.readline()
                except serial.SerialException as e:
                    print(f"[ERROR] Loi doc Serial: {e}")
                    break

                if not raw:
                    # Timeout readline (2s), thu lai
                    dropped_count += 1
                    if dropped_count % 5 == 0:
                        print(f"[WAIT] Chua nhan duoc data trong {dropped_count*2}s. "
                              f"Kiem tra ESP32_Mesh_Tag va cap USB.")
                    continue

                dropped_count = 0  # Reset khi nhan duoc data

                try:
                    line = raw.decode("utf-8", errors="ignore").strip()
                except Exception:
                    continue

                if not line:
                    continue

                # In dong nhap tu Tag de nguoi dung xem
                print(f"  [RX] {line[:100]}{'...' if len(line) > 100 else ''}")

                # Parse JSON
                rssi_map = parse_mesh_json(line)
                if rssi_map is None:
                    # Dong khong phai JSON hop le (comment, debug log, ...)
                    continue

                # Tao ban ghi JSONL va ghi ngay xuong file.
                record = {
                    "room" : room_name,
                    "x"    : x_val,
                    "y"    : y_val,
                    "floor": floor_val,
                    "aps"  : rssi_map,
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                count += 1

                print(f"  [SAVE] {count}/{num_samples} mau | "
                      f"room={room_name} | "
                      f"AP count={len(rssi_map)}")

        print(f"\n[DONE] Da thu {count}/{num_samples} mau cho '{room_name}' "
              f"-> {output_file}")

    except KeyboardInterrupt:
        print(f"\n[STOP] Nguoi dung dung thu thap. Da luu {count} mau.")

    finally:
        if ser.is_open:
            ser.close()


def main():
    args = parse_args()

    if args.port is None:
        args.port = detect_esp32_port()

    # Nhap thong tin vi tri tu nguoi dung
    print("\n[SETUP] Nhap thong tin vi tri thu thap:\n")

    room_name = input("  Ten phong (VD: PHONG_HOC_I303): ").strip()
    if not room_name:
        print("[ERROR] Ten phong khong duoc de trong.")
        sys.exit(1)

    while True:
        try:
            x_value = float(input("  Toa do X (met, VD: 2.5): ").strip())
            y_value = float(input("  Toa do Y (met, VD: 1.8): ").strip())
            break
        except ValueError:
            print("[ERROR] X va Y phai la so thuc. VD: 2.5")

    while True:
        try:
            floor_value = int(input("  Tang (so nguyen, VD: 3): ").strip())
            break
        except ValueError:
            print("[ERROR] Tang phai la so nguyen. VD: 3")

    collect_data(
        port=args.port,
        baud=args.baud,
        output_file=args.output,
        num_samples=args.samples,
        room_name=room_name,
        x=x_value,
        y=y_value,
        floor=floor_value,
    )


if __name__ == "__main__":
    main()
