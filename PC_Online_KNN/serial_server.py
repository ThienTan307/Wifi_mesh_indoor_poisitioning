import argparse
import sys
import os
import time

import serial
import serial.tools.list_ports
from collections import defaultdict
from knn_engine import OnlineKalmanFilter

# Thêm import knn_engine từ cùng thư mục
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

try:
    from knn_engine import load_dataset_auto, build_radio_map, predict_wknn, parse_packet
except ImportError as e:
    print(f"[ERROR] Khong import duoc knn_engine: {e}")
    print("[ERROR] Dam bao file knn_engine.py co cung thu muc voi serial_server.py")
    sys.exit(1)

# ── Cau hinh mac dinh ──────────────────────────────────────────────────────────
DEFAULT_PORT    = "COM19"
DEFAULT_BAUD    = 115200
DEFAULT_DATASET = "../PC_Offline_Collector/dataset_train.txt"
DEFAULT_K       = 5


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
    parser.add_argument("--keep-legacy", action="store_true",
                        help="Giu cac ban ghi cu chua AP ngoai TARGET_BSSIDS (mac dinh: loai bo)")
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

class SerialMeshServer:
    def __init__(self, port: str, baud: int, dataset_path: str, k: int, keep_legacy: bool = False):
        self.port = port
        self.baud = baud
        self.k = k
        
      
        self.tag_kalman_filters = defaultdict(lambda: defaultdict(OnlineKalmanFilter))

       
        candidate_paths = [
            os.path.abspath(dataset_path),
            os.path.abspath(os.path.join(_script_dir, dataset_path)),
            os.path.abspath("../PC_Offline_Collector/dataset_train.txt"),
            os.path.abspath("dataset_train.txt"),
        ]

        self.dataset = []
        for path in candidate_paths:
            if os.path.exists(path):
                print(f"[INFO] Nạp dataset từ: '{path}'...")
                raw = load_dataset_auto(path)
                self.dataset = build_radio_map(raw, drop_legacy=not keep_legacy)
                if self.dataset:
                    print(f"[OK]   Radio map có {len(self.dataset)} ô Fingerprint.")
                    break

        if not self.dataset:
            print("[WARN] Không tìm thấy dataset!")

        self._total_packets = 0
        self._total_skipped = 0

    def _process_packet(self, tag_id: str, raw_rssi_map: dict) -> None:
        """Xử lý 1 gói tin RSSI: Lọc Kalman online -> Dự đoán WKNN + in kết quả."""
        self._total_packets += 1

        if not raw_rssi_map:
            self._total_skipped += 1
            return

        filtered_rssi_map = {}
        for bssid, raw_val in raw_rssi_map.items():
            smoothed_val = self.tag_kalman_filters[tag_id][bssid].update(float(raw_val))
            filtered_rssi_map[bssid] = round(smoothed_val, 2)


        if not self.dataset:
            print(f"[{tag_id}] RSSI (Filtered): {filtered_rssi_map}")
            return

      
        neighbors, x_pred, y_pred = predict_wknn(
            current_rssi=filtered_rssi_map,
            dataset=self.dataset,
            k=self.k
        )

        if x_pred is None or y_pred is None:
            self._total_skipped += 1
            print(f"[WKNN] Tag={tag_id:8s} | Không dự đoán được | AP={len(filtered_rssi_map)}")
            return

        nearest = neighbors[0]
        print(
            f"[WKNN] Tag={tag_id:8s} | X={x_pred:6.2f}m Y={y_pred:6.2f}m | "
            f"Ô gần nhất: {nearest['location']:12s} (d={nearest['distance']:5.1f} dB) | "
            f"AP={len(filtered_rssi_map)}"
        )

    def run(self):
        """Vong lap chinh: mo Serial, doc tung dong, xu ly."""
        print("=" * 60)
        print("  ESP32 MESH GATEWAY - SERIAL WKNN POSITIONING SERVER")
        print(f"  Port   : {self.port} @ {self.baud} baud")
        print(f"  Dataset: {len(self.dataset)} o Fingerprint")
        print(f"  WKNN K : {self.k}")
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

                line = raw.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue

                # In dong comment cua Gateway ra terminal (thong tin network)
                if line.startswith("#"):
                    print(f"[GW] {line[1:].strip()}")
                    continue

                # Parse bang cung ham voi knn_map.py (xu ly ca goi "r" compact va "aps"/"rssi")
                tag_id, rssi_map = parse_packet(line)

                if not rssi_map:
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
        keep_legacy=args.keep_legacy,
    )
    server.run()


if __name__ == "__main__":
    main()