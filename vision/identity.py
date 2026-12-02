"""Visit-scoped, conservative identity candidates in platform coordinates."""
from dataclasses import dataclass
import math
from .models import text, vector, positive


@dataclass(frozen=True)
class IdentityResult:
    assigned: tuple  # (input index, flower ID)
    unresolved: tuple


class FlowerIdRegistry:
    def __init__(self, *, platform_id, visit_id, calibration_id, board_revision,
                 match_radius_mm):
        for v in (platform_id,visit_id,calibration_id,board_revision):
            text(v)
        self.scope=(platform_id,visit_id,calibration_id,board_revision)
        self.radius=positive(match_radius_mm)
        self._points={}
        self._initialized=False

    def associate(self, points, *, scope):
        if scope!=self.scope:
            raise ValueError("identity scope mismatch")
        if type(points) is not tuple:
            raise TypeError("immutable point batch required")
        pts=tuple(vector(p,3) for p in points)
        # Nearby simultaneous estimates are ambiguous, not separate flowers.
        conflicts={i for i,p in enumerate(pts) for j,q in enumerate(pts)
                   if i!=j and math.dist(p,q)<=self.radius}
        if not self._initialized:
            if conflicts or not pts:
                return IdentityResult((),tuple(range(len(pts))))
            self._points={i+1:p for i,p in enumerate(pts)}
            self._initialized=True
            return IdentityResult(tuple((i,i+1) for i in range(len(pts))),())
        edges={i:tuple(fid for fid,q in self._points.items()
                      if math.dist(p,q)<=self.radius) for i,p in enumerate(pts)}
        # Include conflicting observations in the reverse count; never hide
        # a competing candidate by filtering it first.
        counts={fid:sum(fid in ids for ids in edges.values()) for fid in self._points}
        assigned=tuple((i,ids[0]) for i,ids in edges.items()
                       if i not in conflicts and len(ids)==1 and counts[ids[0]]==1)
        used={i for i,_ in assigned}
        # Anchors remain fixed to avoid cumulative drift. New IDs after the
        # first batch require independent evidence, not distance alone.
        return IdentityResult(assigned,tuple(i for i in range(len(pts)) if i not in used))
