"""Rolling stability statistics over the last N processed frames (no device access).

Detection rate counts frames in which an entity was seen (duplicates are not
counted as seen, since the physical marker is ambiguous). Pixel jitter is the
RMS distance of the centre from its window mean. Metric spreads are computed
only from frames that had a metric value; their count is reported with them.
"""
from collections import deque
import math
import numpy as np


def _circular_std_deg(values):
    """Circular standard deviation in degrees (handles the +-180 deg wrap)."""
    a = np.asarray(values, float)
    r = math.hypot(float(np.mean(np.cos(a))), float(np.mean(np.sin(a))))
    return math.degrees(math.sqrt(max(0., -2. * math.log(max(r, 1e-12)))))


def _spread(values):
    v = np.asarray(values, float)
    return {"mean": float(v.mean()), "std": float(v.std()),
            "min": float(v.min()), "max": float(v.max()), "n": int(len(v))}


class Stability:
    def __init__(self, window=30):
        self.resize(window)

    def resize(self, window):
        if type(window) is not int or not 2 <= window <= 1000:
            raise ValueError("集計フレーム数は 2〜1000 にしてください")
        self.window = window
        self.reset()

    def reset(self):
        self.frames = deque(maxlen=self.window)
        self.pair = None

    def update(self, result):
        """Store this frame's samples; previous frames are never mixed into poses."""
        sample = {"entities": {}, "relative": None, "pair": (result["base"], result["target"])}
        for key, e in result["entities"].items():
            if e.get("status") == "ID重複":
                continue
            s = {"center": tuple(e["center_uv_px"])}
            if e["kind"] == "marker":
                row = next(r for r in result["detections"] if r["id"] == e["id"])
                s["edge_px"] = row["mean_edge_px"]
            if "T_cam" in e:
                s["position"] = tuple(np.asarray(e["T_cam"])[:3, 3])
                s["view_angle"] = e["view"]["view_angle_rad"]
            sample["entities"][key] = s
        rel = result.get("relative")
        if rel is not None:
            sample["relative"] = {"xyz": rel["xyz_mm"], "distance": rel["distance_mm"],
                                  "direction": rel["direction_rad"], "yaw": rel["yaw_rad"],
                                  "rotation": rel["rotation_angle_rad"]}
        if sample["pair"] != self.pair:
            # A new base/target pair starts a new relative series.
            for f in self.frames:
                f["relative"] = None
            self.pair = sample["pair"]
        self.frames.append(sample)

    def entity_summary(self, key):
        frames = list(self.frames)
        if not frames:
            return None
        seen = [f["entities"][key] for f in frames if key in f["entities"]]
        out = {"frames": len(frames), "seen": len(seen), "rate": len(seen) / len(frames)}
        if seen:
            c = np.array([s["center"] for s in seen])
            out["center_jitter_px"] = float(np.sqrt(np.mean(np.sum((c - c.mean(0)) ** 2, 1))))
            edges = [s["edge_px"] for s in seen if "edge_px" in s]
            if edges:
                out["edge_px"] = _spread(edges)
            pos = [s["position"] for s in seen if "position" in s]
            if len(pos) >= 2:
                p = np.array(pos)
                out["position_std_mm"] = float(np.sqrt(np.mean(np.sum((p - p.mean(0)) ** 2, 1))))
                out["metric_frames"] = len(pos)
                out["view_angle_deg"] = _spread([math.degrees(s["view_angle"]) for s in seen
                                                 if "view_angle" in s])
        return out

    def relative_summary(self):
        rel = [f["relative"] for f in self.frames if f["relative"] is not None]
        out = {"frames": len(self.frames), "metric_frames": len(rel)}
        if len(rel) < 2:
            return out
        xyz = np.array([r["xyz"] for r in rel])
        out["xyz_std_mm"] = xyz.std(0).tolist()
        out["distance_mm"] = _spread([r["distance"] for r in rel])
        for name in ("direction", "yaw"):
            vals = [r[name] for r in rel if r[name] is not None]
            if len(vals) >= 2:
                out[f"{name}_std_deg"] = _circular_std_deg(vals)
        out["rotation_deg"] = _spread([math.degrees(r["rotation"]) for r in rel])
        return out

    def summary(self, keys):
        return {"window": self.window, "frames": len(self.frames),
                "entities": {k: self.entity_summary(k) for k in keys},
                "relative": self.relative_summary()}
