"""
serial_server.py
----------------
Python backend nhan du lieu RSSI tu ESP32_Mesh_Gateway qua cong Serial (COM),
chay thuat toan WKNN de du doan vi tri, in ket qua ra terminal.

Thay the hoan toan cho mqtt_server.py va knn_online.py.

Luong du lieu:
  [ESP32_Mesh_Tag] --(painlessMesh)--> [ESP32_Mesh_AP] --(painlessMesh)-->
  [ESP32_Mesh_Gateway] --(Serial COM)--> [serial_server.py] --(WKNN)--> ket qua

Format JSON nhan duoc tu Gateway (moi dong = 1 goi tin):
  {"tag_id": "TAG_01", "rssi": {"aa:bb:cc:dd:ee:ff": -45.0, ...}}

Dong bat dau bang "# " la comment (log cua Gateway), bo qua.

Cach chay:
  python serial_server.py --port COM5 --dataset ../PC_Offline_Collector/dataset_train.txt
  python serial_server.py --port COM5 --k 5 --alpha 0.3

Cac tham so:
  --port     COM port noi voi ESP32_Mesh_Gateway (vi du: COM5, /dev/ttyUSB0)
  --baud     Toc do UART (mac dinh: 115200, khop voi Gateway firmware)
  --dataset  Duong dan toi file dataset_train.txt (tuong doi hoac tuyet doi)
  --k        So hang xom K cho WKNN (mac dinh: 5)
  --alpha    He so EMA cho lam muot RSSI (mac dinh: 0.3)
"""

import json
import argparse
import sys
import os
import time

import serial
import serial.tools.list_ports

# Thu them import knn_engine tu cung thu muc
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

try:
    from knn_engine import EMAFilter, load_dataset, predict_wknn, normalize_bssid
except ImportError as e:
    print(f"[ERROR] Khong import duoc knn_engine: {e}")
    print("[ERROR] Dam bao file knn_engine.py co cung thu muc voi serial_server.py")
    sys.exit(1)

# ── Cau hinh mac dinh ──────────────────────────────────────────────────────────
DEFAULT_PORT    = "COM5"
DEFAULT_BAUD    = 115200
DEFAULT_DATASET = "../PC_Offline_Collector/dataset_train.txt"
DEFAULT_K       = 5
DEFAULT_ALPHA   = 0.3


def parse_args():
    parser = argparse.ArgumentParser(
        description="ESP32 Mesh Gateway Serial WKNN Indoor Positioning Server"
    )
    parser.add_argument("--port",    default=DEFAULT_PORT,
                        help=f"COM port cua ESP32_Mesh_Gateway (mac dinh: {DEFAULT_PORT})")
    parser.add_argument("--baud",    default=DEFAULT_BAUD, type=int,
                        help=f"Baud rate UART (mac dinh: {DEFAULT_BAUD})")
    parser.add_argument("--dataset", default=DEFAULT_DATASET,
                        help="Duong dan toi file dataset_train.txt")
    parser.add_argument("--k",       default=DEFAULT_K, type=int,
                        help=f"So hang xom K cho WKNN (mac dinh: {DEFAULT_K})")
    parser.add_argument("--alpha",   default=DEFAULT_ALPHA, type=float,
                        help=f"He so EMA alpha (mac dinh: {DEFAULT_ALPHA})")
    return parser.parse_args()


def list_available_ports():
    """In danh sach cac COM port hien co de nguoi dung chon."""
    ports = serial.tools.list_ports.comports()
    if not ports:
        print("[INFO] Khong tim thay COM port nao.")
        return
    print("[INFO] Danh sach COM port hien co:")
    for p in ports:
        print(f"   {p.device}: {p.description}")


def parse_gateway_payload(raw_line: str) -> tuple[str, dict]:
    """
    Parse 1 dong JSON nhan duoc tu ESP32_Mesh_Gateway.

    Format mong doi:
        {"tag_id": "TAG_01", "rssi": {"aa:bb:cc:...": -45.0, ...}}

    Tra ve:
        (tag_id: str, rssi_map: dict[bssid_norm -> float])
        ("", {}) neu dong khong hop le
    """
    raw_line = raw_line.strip()

    # Bo qua dong comment cua Gateway (bat dau bang '#')
    if not raw_line or raw_line.startswith("#"):
        return "", {}

    # Bo qua dong khong phai JSON
    if not (raw_line.startswith("{") and raw_line.endswith("}")):
        return "", {}

    try:
        data = json.loads(raw_line)
    except json.JSONDecodeError as e:
        print(f"[WARN] JSON parse loi: {e} | Raw: {raw_line[:80]}")
        return "", {}

    if not isinstance(data, dict):
        return "", {}

    tag_id  = str(data.get("tag_id", "")).strip()
    rssi_raw = data.get("rssi", {})

    if not isinstance(rssi_raw, dict):
        print(f"[WARN] Truong 'rssi' khong phai dict: {raw_line[:80]}")
        return tag_id, {}

    # Normalize BSSID keys ve dinh dang chuan lowercase
    rssi_map = {}
    for bssid, val in rssi_raw.items():
        norm = normalize_bssid(bssid)
        if norm and val is not None:
            try:
                rssi_map[norm] = float(val)
            except (TypeError, ValueError):
                pass

    return tag_id, rssi_map


class SerialMeshServer:
    """
    Server doc du lieu tu ESP32_Mesh_Gateway qua Serial COM,
    chay WKNN tren moi goi tin, in ket qua du doan ra terminal.
    """

    def __init__(self, port: str, baud: int, dataset_path: str, k: int, alpha: float):
        self.port    = port
        self.baud    = baud
        self.k       = k
        self.ema     = EMAFilter(alpha=alpha)

        # -- 1. Tim va nap dataset fingerprint ---------------------
        candidate_paths = [
            os.path.abspath(dataset_path),
            os.path.abspath(os.path.join(_script_dir, dataset_path)),
            os.path.abspath("../PC_Offline_Collector/dataset_train.txt"),
            os.path.abspath("dataset_train.txt"),
        ]

        self.dataset = []
        for path in candidate_paths:
            if os.path.exists(path):
                print(f"[INFO] Nap dataset tu: '{path}'...")
                self.dataset = load_dataset(path)
                if self.dataset:
                    print(f"[OK]   Nap thanh cong {len(self.dataset)} mau Fingerprint.")
                    break

        if not self.dataset:
            print("[WARN] Khong tim thay dataset! WKNN se khong du doan duoc.")
            print("[WARN] Cu phap: --dataset <duong_dan_toi_dataset_train.txt>")

        # -- 2. Thong ke hoat dong ---------------------------------
        self._total_packets  = 0
        self._total_skipped  = 0
        self._last_print_ts  = time.monotonic()

    def _process_packet(self, tag_id: str, rssi_map: dict) -> None:
        """Xu ly 1 goi tin RSSI: loc EMA + du doan WKNN + in ket qua."""
        self._total_packets += 1

        if not rssi_map:
            self._total_skipped += 1
            return

        # -- Ap dung EMA de lam muot RSSI truoc khi chay WKNN --
        smoothed = {bssid: self.ema.update(bssid, int(val))
                    for bssid, val in rssi_map.items()}

        if not self.dataset:
            # In RSSI thuan tuy neu chua co dataset
            print(f"[{tag_id}] RSSI: {json.dumps(smoothed)}")
            return

        # -- Chay thuat toan WKNN --------------------------------
        predicted_room, confidence, k_neighbors, x_pred, y_pred = predict_wknn(
            current_rssi=smoothed,
            dataset=self.dataset,
            k=self.k
        )

        # -- Tim tang (floor) pho bien nhat tu k_neighbors -------
        floors = [nb.get("floor") for nb in k_neighbors if nb.get("floor") is not None]
        predicted_floor = max(set(floors), key=floors.count) if floors else None

        # -- In ket qua du doan ra terminal ----------------------
        if x_pred is not None and y_pred is not None:
            print(
                f"[WKNN] Tag={tag_id:8s} | Phong: {predicted_room:20s} | "
                f"X={x_pred:6.2f}m Y={y_pred:6.2f}m | "
                f"Tang={predicted_floor} | "
                f"Conf={confidence:5.1f}% | "
                f"AP={len(smoothed)}"
            )
        else:
            print(
                f"[WKNN] Tag={tag_id:8s} | Phong: {predicted_room:20s} | "
                f"Conf={confidence:5.1f}% | AP={len(smoothed)} "
                f"(Fingerprint chua co X/Y)"
            )

    def run(self):
        """Vong lap chinh: mo Serial, doc tung dong, xu ly."""
        print("=" * 60)
        print("  ESP32 MESH GATEWAY - SERIAL WKNN POSITIONING SERVER")
        print(f"  Port   : {self.port} @ {self.baud} baud")
        print(f"  Dataset: {len(self.dataset)} mau Fingerprint")
        print(f"  WKNN K : {self.k} | EMA alpha: {self.ema.alpha}")
        print("=" * 60)

        try:
            ser = serial.Serial(self.port, self.baud, timeout=1)
            print(f"[OK] Mo thanh cong cong {self.port}. Dang lang nghe...\n")
        except serial.SerialException as e:
            print(f"[ERROR] Khong mo duoc cong {self.port}: {e}")
            list_available_ports()
            sys.exit(1)

        try:
            while True:
                try:
                    raw = ser.readline()
                except serial.SerialException as e:
                    print(f"[ERROR] Mat ket noi Serial: {e}")
                    break

                if not raw:
                    continue  # Timeout readline, thu lai

                try:
                    line = raw.decode("utf-8", errors="ignore").strip()
                except Exception:
                    continue

                if not line:
                    continue

                # In dong comment cua Gateway ra terminal (thong tin network)
                if line.startswith("#"):
                    print(f"[GW] {line[1:].strip()}")
                    continue

                # Parse va xu ly goi tin JSON
                tag_id, rssi_map = parse_gateway_payload(line)

                if not tag_id and not rssi_map:
                    # Dong khong hop le, bo qua im lang
                    self._total_skipped += 1
                    continue

                self._process_packet(tag_id, rssi_map)

        except KeyboardInterrupt:
            print(f"\n[INFO] Dung server (Ctrl+C).")
            print(f"[STAT] Tong goi tin: {self._total_packets} | Bo qua: {self._total_skipped}")
        finally:
            if ser.is_open:
                ser.close()
                print(f"[INFO] Da dong cong {self.port}.")


def main():
    args = parse_args()
    server = SerialMeshServer(
        port=args.port,
        baud=args.baud,
        dataset_path=args.dataset,
        k=args.k,
        alpha=args.alpha,
    )
    server.run()


if __name__ == "__main__":
    main()
