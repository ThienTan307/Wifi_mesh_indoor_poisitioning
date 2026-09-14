import math
import json
import os
from collections import defaultdict, Counter
import numpy as np # Bổ sung numpy cho Particle Filter

TARGET_BSSIDS = (
    "14:63:93:8C:FA:6D",   
    "70:4B:CA:5D:DC:E9",   
    "58:2A:BD:D3:57:E1",   
    "3C:8A:1F:D4:A0:DD"    
)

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
                    rssi = float(ap.get("ema", ap.get("rssi", -100.0)))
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

def euclidean_distance(current_rssi: dict[str, float], train_point: dict, missing_penalty: float = 2.0) -> float:
    dist_sq = 0.0
    train_rssi = train_point.get("rssi_map", {})

    current_aps = set(current_rssi.keys())
    train_aps = set(train_rssi.keys())

    common_aps = current_aps.intersection(train_aps)
    for bssid in common_aps:
        diff = current_rssi[bssid] - train_rssi[bssid]
        dist_sq += diff * diff

    missing_aps = current_aps.symmetric_difference(train_aps)
    for bssid in missing_aps:
        dist_sq += (missing_penalty ** 2)

    if not common_aps:
        return float('inf')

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
                 sigma: float = 15.0) -> tuple[list[dict], float | None, float | None]:
    if not dataset or not current_rssi:
        return [], None, None

    distances = []
    for point in dataset:
        d = euclidean_distance(current_rssi, point)
        distances.append({
            "distance": d,
            "location": point.get("location", "N/A"),
            "x": point.get("x"),
            "y": point.get("y"),
            "floor": point.get("floor")
        })

    distances.sort(key=lambda x: x["distance"])
    k_neighbors = distances[:min(k, len(distances))]

    # Tính toán trực tiếp tọa độ X, Y dựa trên K hàng xóm (không dự đoán phòng)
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

# --- THUẬT TOÁN PARTICLE FILTER (Được chuyển từ Tkinter sang Engine) ---
class ParticleFilter:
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
        particles[:, 2] = self.rng.normal(0, 0.05, self.num_particles)
        particles[:, 3] = self.rng.normal(0, 0.05, self.num_particles)
        weights = np.ones(self.num_particles) / self.num_particles
        return particles, weights

    def predict(self, std_pos=0.00, std_vel=0.00):
        self.particles[:, 0] += self.particles[:, 2] + self.rng.normal(0, std_pos, self.num_particles)
        self.particles[:, 1] += self.particles[:, 3] + self.rng.normal(0, std_pos, self.num_particles)
        self.particles[:, 2] += self.rng.normal(0, std_vel, self.num_particles)
        self.particles[:, 3] += self.rng.normal(0, std_vel, self.num_particles)
        
        self.particles[:, 0] = np.clip(self.particles[:, 0], 0, self.width)
        self.particles[:, 1] = np.clip(self.particles[:, 1], 0, self.height)

    def update(self, z_x: float, z_y: float, sensor_std: float = 5.0):
        distances = np.hypot(self.particles[:, 0] - z_x, self.particles[:, 1] - z_y)
        self.weights *= np.exp(-(distances ** 2) / (2 * sensor_std ** 2))
        self.weights += 1e-300  
        self.weights /= np.sum(self.weights)

    def resample(self):
        indices = self.rng.choice(self.num_particles, size=self.num_particles, p=self.weights)
        self.particles[:] = self.particles[indices]
        self.weights.fill(1.0 / self.num_particles)

    def estimate(self):
        est_x = np.average(self.particles[:, 0], weights=self.weights)
        est_y = np.average(self.particles[:, 1], weights=self.weights)
        return est_x, est_y
        
    def reset_around(self, x: float, y: float, spread: float = 0.5):
        self.particles[:, 0] = np.random.normal(x, spread, self.num_particles)
        self.particles[:, 1] = np.random.normal(y, spread, self.num_particles)
        self.weights.fill(1.0 / self.num_particles)