"""Offline, independent pistil annotation state and exclusive JSON export."""
from dataclasses import asdict
import json
from pathlib import Path
import re
from .recognition_quality import Truth, _resolution

class Annotation:
    def __init__(self, resolution):
        self.resolution = _resolution(resolution)
        self._truths = []
        self._start = None
        self._cursor = None
        self._pending = None
        self._complete = False

    @property
    def truths(self):
        return tuple(self._truths)

    @property
    def complete(self):
        return self._complete

    @property
    def pending(self):
        return self._pending

    @property
    def preview(self):
        if self._start is None or self._cursor is None:
            return None
        return self._bounds(self._start, self._cursor)

    def _point(self, point):
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError("two integer pixel coordinates required")
        x, y = point
        w, h = self.resolution
        if type(x) is not int or type(y) is not int or not (0 <= x < w and 0 <= y < h):
            raise ValueError("point outside original image")
        return x, y

    @staticmethod
    def _bounds(a, b):
        return min(a[0],b[0]), min(a[1],b[1]), max(a[0],b[0]), max(a[1],b[1])

    def begin(self, point):
        point = self._point(point)
        if self._pending is not None or self._start is not None:
            raise ValueError("finish or cancel current annotation first")
        self._complete = False
        self._start = self._cursor = point

    def move(self, point):
        point = self._point(point)
        if self._start is not None:
            self._cursor = point

    def end(self, point):
        point = self._point(point)
        if self._start is None:
            raise ValueError("no drag in progress")
        box = self._bounds(self._start, point)
        self._start = self._cursor = None
        if box[0] == box[2] or box[1] == box[3]:
            raise ValueError("box must have positive width and height")
        self._pending = box

    def center(self, point):
        x,y = self._point(point)
        if self._pending is None:
            raise ValueError("draw box first")
        a,b,c,d = self._pending
        if not (a <= x <= c and b <= y <= d):
            raise ValueError("center must be inside pending box")
        truth = Truth(self._pending, (x,y))
        if truth in self._truths:
            raise ValueError("identical annotation already present")
        self._truths.append(truth)
        self._pending = None
        self._complete = False

    def undo(self):
        self._complete = False
        if self._start is not None or self._pending is not None:
            self._start = self._cursor = self._pending = None
        elif self._truths:
            self._truths.pop()

    def confirm_complete(self):
        if self._start is not None or self._pending is not None:
            raise ValueError("unfinished annotation")
        self._complete = True

    def document(self, image_sha256):
        if not self._complete:
            raise ValueError("explicit completeness confirmation required")
        if not isinstance(image_sha256,str) or not re.fullmatch(r"[0-9a-f]{64}",image_sha256):
            raise ValueError("invalid source digest")
        return {"image_sha256":image_sha256,
                "resolution":list(self.resolution),
                "complete_pistil_annotation":True,
                "pistils":[asdict(t) for t in self._truths]}

def save_annotation(path, annotation, image_sha256):
    # Serialize before exclusive creation; never overwrite an existing file.
    payload=json.dumps(annotation.document(image_sha256),indent=2,allow_nan=False)+"\n"
    with Path(path).open("x",encoding="utf-8") as f:
        f.write(payload)
