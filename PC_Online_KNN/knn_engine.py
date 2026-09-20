import math
import json
import os
from collections import defaultdict
import numpy as np


def normalize_bssid(raw_bssid: str | None) -> str:
    """Chuẩn hóa BSSID về định dạng MAC chuẩn lowercase, bỏ dấu : full-width."""
    if raw_bssid is None:
        return ""
    value = str(raw_bssid).strip().lower()
    value = value.replace("：", ":").replace(";", ":")
    value = value.replace(" ", "").replace("\t", "")
    value = value.replace("\u200b", "")
    if value.count(":") >= 5:
        parts = [p for p in value.split(":") if p]
        if all(len(p) in (2, 1) for p in parts):
            value = ":".join(parts)
    return value.strip()


# Thứ tự phải KHỚP TUYỆT ĐỐI với thứ tự AP trong gói compact "r" mà ESP32 gửi.
# [FIX] Chuẩn hóa về lowercase để khớp với key trong dataset (trước đây để chữ HOA
# nên gói "r" không bao giờ khớp dataset -> khoảng cách = inf -> không có tọa độ).
TARGET_BSSIDS = tuple(normalize_bssid(b) for b in (
    # "14:63:93:8C:FA:6D",
    "20:50:0D:E3:E6:31",
    "70:4B:CA:5D:DC:E9",
    "58:2A:BD:D3:57:E1",
    "3C:8A:1F:D4:A0:DD",
))

# AP không thu được coi như ở mức sàn này (dataset đã loại giá trị <= -99).
MISSING_RSSI = -100.0

_warned: set[str] = set()


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        print(msg)


def parse_packet(raw_line: str) -> tuple[str, dict[str, float]]:
    if not raw_line or not isinstance(raw_line, str):
        return "", {}

    raw_line = raw_line.strip()
    if not raw_line:
        return "", {}

    # Trường hợp 1: JSON payload
    if raw_line.startswith("{") and raw_line.endswith("}"):
        try:
            data = json.loads(raw_line)
            if not isinstance(data, dict):
                return "", {}

            location = (
                data.get("i", "")
                or data.get("loc", "")
                or data.get("location", "")
                or data.get("room", "")
                or data.get("tag_id", "")
            )
            rssi_map = {}
            compact_rssi = data.get("r")
            if isinstance(compact_rssi, list):
                if len(compact_rssi) != len(TARGET_BSSIDS):
                    _warn_once(
                        "len",
                        f"[WARN] Gói 'r' có {len(compact_rssi)} giá trị nhưng TARGET_BSSIDS có "
                        f"{len(TARGET_BSSIDS)} AP -> thứ tự AP có thể bị lệch, hãy kiểm tra firmware ESP32.",
                    )
                for bssid, rssi in zip(TARGET_BSSIDS, compact_rssi):
                    try:
                        val = float(rssi)
                        if val > -99.0:  # Chỉ lấy giá trị hợp lệ, bỏ qua -100
                            rssi_map[bssid] = val
                    except (TypeError, ValueError):
                        pass
                return location, rssi_map

            aps = data.get("aps", data.get("rssi", []))

            if isinstance(aps, dict):
                for bssid, rssi in aps.items():
                    bssid_norm = normalize_bssid(bssid)
                    if bssid_norm and rssi is not None:
                        val = float(rssi)
                        if val > -99.0:
                            rssi_map[bssid_norm] = val
            else:
                for ap in aps:
                    if not isinstance(ap, dict):
                        continue
                    bssid = normalize_bssid(ap.get("bssid") or ap.get("mac") or "")
                    rssi = float(ap.get("rssi", -100.0))
                    if bssid and rssi > -99.0:
                        rssi_map[bssid] = rssi
            return location, rssi_map
        except Exception:
            pass

    # Trường hợp 2: "TenPhong,BSSID1:RSSI1|..." hoặc "SSID:RSSI,BSSID|..."
    location = ""
    tokens_part = raw_line

    if "," in raw_line and not raw_line.startswith("SSID") and ":" not in raw_line.split(",")[0]:
        parts = raw_line.split(",", 1)
        location = parts[0].strip()
        tokens_part = parts[1]

    rssi_map = {}
    tokens = tokens_part.split("|")

    for token in tokens:
        token = token.strip()
        if not token:
            continue

        if "," in token:
            comma_parts = token.rsplit(",", 1)
            ssid_rssi_part = comma_parts[0].strip()
            bssid_part = comma_parts[1].strip().lower()

            if ":" in ssid_rssi_part:
                rssi_str = ssid_rssi_part.rsplit(":", 1)[1].strip()
                try:
                    rssi_val = float(rssi_str)
                    bssid_norm = normalize_bssid(bssid_part)
                    if bssid_norm and rssi_val > -99.0:
                        rssi_map[bssid_norm] = rssi_val
                except ValueError:
                    pass
        elif ":" in token:
            colon_parts = token.rsplit(":", 1)
            bssid_ssid = colon_parts[0].strip()
            rssi_str = colon_parts[1].strip()

            bssid = bssid_ssid.split("|")[0].strip() if "|" in bssid_ssid else bssid_ssid.strip()
            bssid_norm = normalize_bssid(bssid)
            try:
                rssi_val = float(rssi_str)
                if bssid_norm and rssi_val > -99.0:
                    rssi_map[bssid_norm] = rssi_val
            except ValueError:
                pass

    return location, rssi_map


def load_dataset(filepath: str) -> list[dict]:
    dataset = []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue

                if line.startswith("{") and line.endswith("}"):
                    try:
                        obj = json.loads(line)
                        room = str(obj.get("room", "") or obj.get("Room", "") or obj.get("location", "")).strip()
                        aps = obj.get("aps", {})
                        if not room or not aps:
                            continue

                        rssi_map = {normalize_bssid(bssid): float(rssi)
                                    for bssid, rssi in aps.items()
                                    if normalize_bssid(bssid) and rssi is not None and float(rssi) > -99.0}

                        x_val = obj.get("x")
                        y_val = obj.get("y")
                        floor_val = obj.get("floor")

                        dataset.append({
                            "location": room,
                            "rssi_map": rssi_map,
                            "x": float(x_val) if x_val is not None else None,
                            "y": float(y_val) if y_val is not None else None,
                            "floor": int(floor_val) if floor_val is not None else None,
                        })
                        continue
                    except (json.JSONDecodeError, ValueError, TypeError):
                        pass

                location, rssi_map = parse_packet(line)
                if location and rssi_map:
                    dataset.append({
                        "location": location,
                        "rssi_map": rssi_map,
                        "x": None,
                        "y": None,
                        "floor": None
                    })
    except Exception as e:
        print(f"[ERROR] Không thể mở dataset_train.txt tại '{filepath}': {e}")
    return dataset


def load_dataset_v2(filepath: str) -> list[dict]:
    dataset = []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    obj = json.loads(line)
                    room = str(obj.get("room", "") or obj.get("Room", "") or obj.get("location", "")).strip()
                    aps = obj.get("aps", {})
                    if not room or not aps:
                        continue

                    rssi_map = {normalize_bssid(bssid): float(rssi)
                                for bssid, rssi in aps.items()
                                if normalize_bssid(bssid) and rssi is not None and float(rssi) > -99.0}

                    x_val = obj.get("x")
                    y_val = obj.get("y")
                    floor_val = obj.get("floor")

                    dataset.append({
                        "location": room,
                        "rssi_map": rssi_map,
                        "x": float(x_val) if x_val is not None else None,
                        "y": float(y_val) if y_val is not None else None,
                        "floor": int(floor_val) if floor_val is not None else None
                    })
                except (json.JSONDecodeError, ValueError, TypeError) as e:
                    print(f"[WARN] Dòng {line_num} trong '{filepath}' không hợp lệ: {e}")
                    continue
    except Exception as e:
        print(f"[ERROR] Không thể mở dataset v2 tại '{filepath}': {e}")
    return dataset


def load_dataset_auto(filepath: str) -> list[dict]:
    ext = os.path.splitext(filepath)[1].lower()

    if ext == ".jsonl":
        return load_dataset_v2(filepath)

    if ext == ".txt":
        txt_data = load_dataset(filepath)
        if txt_data:
            return txt_data
        base = os.path.splitext(filepath)[0]
        v2_path = base + ".jsonl"
        if os.path.exists(v2_path):
            v2_data = load_dataset_v2(v2_path)
            if v2_data:
                return v2_data
        return []

    if os.path.exists(filepath):
        try:
            result = load_dataset_v2(filepath)
            if result:
                return result
        except Exception:
            pass
        return load_dataset(filepath)

    return []


def build_radio_map(dataset: list[dict],
                    bssids: tuple = TARGET_BSSIDS,
                    drop_legacy: bool = True,
                    verbose: bool = True) -> list[dict]:
    """
    [MỚI] Dựng radio map đúng nghĩa: MỖI TỌA ĐỘ (x, y) CHỈ CÓ MỘT fingerprint.

    - Gộp các bản ghi trùng (x, y): RSSI của mỗi AP = trung bình các lần đo có thấy AP đó
      (lần đo bị lỡ AP không bị kéo xuống -100).
    - drop_legacy=True: bỏ các bản ghi có chứa AP không nằm trong TARGET_BSSIDS
      (ví dụ 14:63:93:8c:fa:6d đã bị loại khỏi hệ thống). Đó chính là đợt đo cũ có mức RSSI
      thấp hơn ~15-35 dB so với các đợt sau, trộn vào sẽ làm sai lệch radio map.
    - Chỉ giữ lại các AP thuộc TARGET_BSSIDS.

    Kết quả cùng schema với load_dataset nên predict_wknn dùng được ngay.
    """
    allowed = set(bssids)
    groups: dict[tuple, list] = defaultdict(list)
    dropped_legacy = 0
    skipped_no_xy = 0

    def _collect(drop: bool):
        nonlocal dropped_legacy, skipped_no_xy
        groups.clear()
        dropped_legacy = 0
        skipped_no_xy = 0
        for p in dataset:
            if p.get("x") is None or p.get("y") is None:
                skipped_no_xy += 1
                continue
            rssi = p.get("rssi_map", {})
            if drop and any(b not in allowed for b in rssi):
                dropped_legacy += 1
                continue
            rssi = {b: v for b, v in rssi.items() if b in allowed}
            if not rssi:
                continue
            groups[(round(p["x"], 3), round(p["y"], 3))].append((p, rssi))

    _collect(drop_legacy)
    if drop_legacy and not groups:
        print("[WARN] Loại bản ghi cũ xong thì radio map rỗng -> giữ lại toàn bộ bản ghi.")
        _collect(False)

    radio_map = []
    for (x, y), items in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        per_ap = defaultdict(list)
        for _, r in items:
            for b, v in r.items():
                per_ap[b].append(v)
        first = items[0][0]
        radio_map.append({
            "location": first["location"],
            "rssi_map": {b: float(np.mean(v)) for b, v in per_ap.items()},
            "x": x,
            "y": y,
            "floor": first.get("floor"),
            "n_samples": len(items),
        })

    if verbose:
        print(f"[RADIO MAP] {len(dataset)} bản ghi -> {len(radio_map)} ô fingerprint "
              f"(bỏ {dropped_legacy} bản ghi cũ chứa AP ngoài TARGET_BSSIDS, "
              f"{skipped_no_xy} bản ghi thiếu x/y).")
    return radio_map


def euclidean_distance(current_rssi: dict[str, float],
                       train_point: dict,
                       bssids: tuple = TARGET_BSSIDS,
                       missing_rssi: float = MISSING_RSSI) -> float:
    """
    [FIX] Tính khoảng cách trên CÙNG một không gian AP cố định (bssids) cho mọi fingerprint.
    AP không thu được = missing_rssi (-100 dBm).

    Cách cũ chỉ cộng 4 (=2^2) cho mỗi AP lệch tập -> một fingerprint thiếu AP mạnh nhất
    (ví dụ live -50 dBm) chỉ bị phạt 2 dB nên vẫn thắng oan, và fingerprint ít AP luôn có lợi.
    """
    train_rssi = train_point.get("rssi_map", {})
    dist_sq = 0.0
    has_common = False
    for b in bssids:
        c = current_rssi.get(b)
        t = train_rssi.get(b)
        if c is not None and t is not None:
            has_common = True
        dist_sq += ((missing_rssi if c is None else c) - (missing_rssi if t is None else t)) ** 2
    if not has_common:
        return float("inf")
    return math.sqrt(dist_sq)


def interpolate_coordinates(
    k_neighbors: list[dict],
    sigma: float = 15.0
) -> tuple[float | None, float | None]:
    weighted_sum_x = 0.0
    weighted_sum_y = 0.0
    total_weight = 0.0

    for item in k_neighbors:
        x = item.get("x")
        y = item.get("y")

        if x is None or y is None:
            continue

        d = item["distance"]
        w = math.exp(-(d ** 2) / (sigma ** 2))

        weighted_sum_x += w * x
        weighted_sum_y += w * y
        total_weight += w

    if total_weight <= 0:
        return None, None

    x_pred = weighted_sum_x / total_weight
    y_pred = weighted_sum_y / total_weight
    return round(x_pred, 4), round(y_pred, 4)


def predict_wknn(current_rssi: dict[str, float],
                 dataset: list[dict],
                 k: int = 5,
                 sigma: float = 15.0,
                 bssids: tuple = TARGET_BSSIDS) -> tuple[list[dict], float | None, float | None]:
    if not dataset or not current_rssi:
        return [], None, None

    allowed = set(bssids)
    current = {b: v for b, v in current_rssi.items() if b in allowed}
    if not current:
        return [], None, None

    distances = []
    for point in dataset:
        d = euclidean_distance(current, point, bssids)
        if not math.isfinite(d):
            continue
        distances.append({
            "distance": d,
            "location": point.get("location", "N/A"),
            "x": point.get("x"),
            "y": point.get("y"),
            "floor": point.get("floor")
        })

    if not distances:
        return [], None, None

    distances.sort(key=lambda x: x["distance"])
    k_neighbors = distances[:min(k, len(distances))]

    x_pred, y_pred = interpolate_coordinates(k_neighbors, sigma=sigma)

    return k_neighbors, x_pred, y_pred


def print_prediction(neighbors: list[dict] | None = None,
                     x_pred: float | None = None,
                     y_pred: float | None = None) -> None:
    try:
        nb_count = len(neighbors) if neighbors else 0
        print(f"[PREDICTION] Dựa trên {nb_count} điểm hàng xóm gần nhất:")
        if x_pred is not None and y_pred is not None:
            print(f"[POSITION]   X: {x_pred:.4f} m | Y: {y_pred:.4f} m")
        else:
            print(f"[POSITION]   Không có tọa độ (dataset chưa có X/Y)")
        if neighbors:
            for n in neighbors:
                loc = n.get("location", "?")
                dist = n.get("distance", float("nan"))
                x = n.get("x")
                y = n.get("y")
                coord_str = f"  x={x:.2f} y={y:.2f}" if x is not None and y is not None else "  no coord"
                print(f"  - {loc:25s}  dist={dist:.3f}{coord_str}")
    except Exception as e:
        print(f"[PREDICTION ERROR] Không thể in kết quả: {e}")


class ParticleFilter:
    """
    Lọc hạt cho vị trí (x, y).

    [FIX] So với bản cũ:
      - sensor_std 5.0 m -> 1.5 m: với 5 m thì trọng số gần như bằng nhau trong mọi trường hợp
        (exp(-d^2/50) ~ 0.95 khi d = 1.5 m) nên bộ lọc gần như không bám theo phép đo.
      - std_pos/std_vel = 0 -> có nhiễu quá trình (random walk): trước đây sau vài lần resample
        toàn bộ hạt trở thành bản sao của nhau (suy biến), không còn khả năng di chuyển.
      - Vận tốc khởi tạo = 0 (không có cảm biến chuyển động, mô hình vận tốc ngẫu nhiên cố định
        làm hạt trôi vô nghĩa).
      - Resample hệ thống (systematic) thay cho rng.choice, ít nhiễu hơn.
    """

    def __init__(self, num_particles: int, width: float, height: float):
        self.num_particles = num_particles
        self.width = width
        self.height = height
        self.rng = np.random.default_rng()
        self.particles, self.weights = self._init_particles()

    def _init_particles(self):
        particles = np.zeros((self.num_particles, 4))
        particles[:, 0] = self.rng.uniform(0, self.width, self.num_particles)
        particles[:, 1] = self.rng.uniform(0, self.height, self.num_particles)
        weights = np.ones(self.num_particles) / self.num_particles
        return particles, weights

    def predict(self, std_pos: float = 0.35, std_vel: float = 0.0):
        n = self.num_particles
        self.particles[:, 0] += self.particles[:, 2] + self.rng.normal(0, std_pos, n)
        self.particles[:, 1] += self.particles[:, 3] + self.rng.normal(0, std_pos, n)
        if std_vel > 0:
            self.particles[:, 2] += self.rng.normal(0, std_vel, n)
            self.particles[:, 3] += self.rng.normal(0, std_vel, n)

        self.particles[:, 0] = np.clip(self.particles[:, 0], 0, self.width)
        self.particles[:, 1] = np.clip(self.particles[:, 1], 0, self.height)

    def update(self, z_x: float, z_y: float, sensor_std: float = 1.5):
        distances = np.hypot(self.particles[:, 0] - z_x, self.particles[:, 1] - z_y)
        w = self.weights * np.exp(-(distances ** 2) / (2 * sensor_std ** 2)) + 1e-300
        s = np.sum(w)
        if not np.isfinite(s) or s <= 0:
            w = np.ones(self.num_particles)
            s = float(self.num_particles)
        self.weights = w / s

    def resample(self):
        n = self.num_particles
        positions = (self.rng.random() + np.arange(n)) / n
        cumulative = np.cumsum(self.weights)
        cumulative[-1] = 1.0
        indices = np.searchsorted(cumulative, positions)
        self.particles[:] = self.particles[indices]
        self.weights.fill(1.0 / n)

    def estimate(self):
        est_x = np.average(self.particles[:, 0], weights=self.weights)
        est_y = np.average(self.particles[:, 1], weights=self.weights)
        return est_x, est_y

    def reset_around(self, x: float, y: float, spread: float = 0.5):
        n = self.num_particles
        self.particles[:, 0] = np.clip(self.rng.normal(x, spread, n), 0, self.width)
        self.particles[:, 1] = np.clip(self.rng.normal(y, spread, n), 0, self.height)
        self.particles[:, 2] = 0.0
        self.particles[:, 3] = 0.0
        self.weights.fill(1.0 / n)

# Thêm vào cuối file knn_engine.py

class OnlineKalmanFilter:
    """
    Bộ lọc Kalman 1 chiều theo thời gian thực (online) cho từng BSSID của từng Tag.
    Dùng để làm mượt RSSI thời gian thực trước khi đưa vào WKNN, giúp đồng bộ 
    với dữ liệu đã qua Kalman/Median trong dataset_train.txt.
    """
    def __init__(self, Q: float = 1e-4, R: float = 0.1):
        self.Q = Q  # Nhiễu hệ thống (Process noise)
        self.R = R  # Nhiễu đo lường (Measurement noise)
        self.x_est = None  # Giá trị ước lượng hiện tại
        self.P = 1.0       # Sai số ước lượng

    def update(self, z: float) -> float:
        if self.x_est is None:
            self.x_est = z
            self.P = 1.0
        else:
            # Predict
            x_pred = self.x_est
            P_pred = self.P + self.Q
            
            # Update
            K = P_pred / (P_pred + self.R)
            self.x_est = x_pred + K * (z - x_pred)
            self.P = (1 - K) * P_pred
            
        return self.x_est