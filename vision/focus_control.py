"""Diagnostic focus controls with injected backend; no device opening."""
import math


def read_value(backend, prop):
    try:
        value = float(backend.get(prop))
        return value if math.isfinite(value) else None
    except Exception:
        return None


def autofocus_label(value):
    return "ON" if value == 1 else "OFF" if value in (0, 2) else "UNKNOWN"


def switch_label(result):
    if "blocked" in result:
        return "UNKNOWN - use A or M"
    if result["set_returned_true"] and result["readback_matches"]:
        return "OK (driver readback)"
    return "FAILED / NOT VERIFIED"


class FocusControl:
    def __init__(self, backend, autofocus_prop, focus_prop):
        self.backend = backend
        self.af_prop = autofocus_prop
        self.focus_prop = focus_prop

    def snapshot(self):
        return {"autofocus_reported": read_value(self.backend, self.af_prop),
                "focus_reported": read_value(self.backend, self.focus_prop)}

    def _set(self, prop, value, *, expected_mode=None):
        before = read_value(self.backend, prop)
        try:
            accepted = bool(self.backend.set(prop, value))
        except Exception:
            accepted = False
        after = read_value(self.backend, prop)
        matches = (autofocus_label(after) == expected_mode if expected_mode is not None
                   else after is not None and abs(after-value)<1e-6)
        return {"requested": value, "before": before, "after": after,
                "set_returned_true": accepted,
                "readback_matches": matches,
                "changed": before is not None and after is not None and before != after}

    def autofocus(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("boolean required")
        return self._set(self.af_prop, int(enabled), expected_mode="ON" if enabled else "OFF")

    def toggle(self):
        current = read_value(self.backend, self.af_prop)
        mode = autofocus_label(current)
        if mode == "UNKNOWN":
            return {"blocked": "autofocus state unknown"}
        return self.autofocus(mode == "OFF")

    def adjust(self, delta):
        if type(delta) is not int or delta not in (-10,-1,1,10):
            raise ValueError("invalid step")
        if autofocus_label(read_value(self.backend, self.af_prop)) != "OFF":
            return {"blocked": "autofocus must report off"}
        current = read_value(self.backend, self.focus_prop)
        if current is None or current < 0:
            return {"blocked": "focus readback unavailable"}
        target = max(0, current + delta)
        return self._set(self.focus_prop, target)
