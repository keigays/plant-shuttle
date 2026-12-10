"""Pure planning helpers for offline dataset collection; no IO or model access."""
import math


def frame_indices(frame_count, fps, interval_seconds):
    """Sample by nominal frame time, not a guarantee of actual video timestamps."""
    if type(frame_count) is not int or frame_count <= 0:
        raise ValueError("positive frame count required")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
           for v in (fps, interval_seconds)):
        raise ValueError("positive finite fps and interval required")
    step = fps * interval_seconds
    if not math.isfinite(step) or step < 1:
        raise ValueError("interval must be at least one nominal frame")
    result = []
    n = 0
    while True:
        position = n * step
        if position >= frame_count:
            break
        result.append(math.floor(position))
        n += 1
    return tuple(result)


def validate_group_splits(assignments):
    """Reject a capture group appearing in multiple splits; no random frame split."""
    allowed = {"train", "val", "test"}
    seen = {}
    for group, split in assignments:
        if not isinstance(group, str) or not group.strip() or group != group.strip():
            raise ValueError("nonempty canonical capture group required")
        if split not in allowed:
            raise ValueError("unknown split")
        if group in seen and seen[group] != split:
            raise ValueError("capture group leakage")
        seen[group] = split
    if set(seen.values()) != allowed:
        raise ValueError("independent groups required for all three splits")
    return dict(sorted(seen.items()))
