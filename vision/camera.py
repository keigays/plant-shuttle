"""Observation-only image sources. No implicit device access."""
from dataclasses import dataclass
from pathlib import Path
import time
import numpy as np
from .models import FrameStamp, exact, finite, text


@dataclass(frozen=True)
class CapturedFrame:
    stamp: FrameStamp
    bgr_bytes: bytes
    provenance: str
    acquisition_started: float
    acquisition_finished: float

    def __post_init__(self):
        exact(self.stamp, FrameStamp)
        if type(self.bgr_bytes) is not bytes or len(self.bgr_bytes)!=3*self.stamp.resolution[0]*self.stamp.resolution[1]:
            raise ValueError("invalid immutable BGR image")
        if self.provenance not in ("saved","synthetic","live_unverified"):
            raise ValueError("unknown provenance")
        a,b=finite(self.acquisition_started),finite(self.acquisition_finished)
        if not a<=self.stamp.captured_at<=b:
            raise ValueError("invalid acquisition interval")

    def image(self):
        w,h=self.stamp.resolution
        return np.frombuffer(self.bgr_bytes,dtype=np.uint8).reshape(h,w,3)

    @classmethod
    def from_array(cls,stamp,image,provenance,started,finished):
        exact(stamp,FrameStamp)
        w,h=stamp.resolution
        if not isinstance(image,np.ndarray) or image.dtype!=np.uint8 or image.shape!=(h,w,3):
            raise ValueError("unexpected BGR resolution/type")
        return cls(stamp,image.tobytes(),provenance,started,finished)


def load_saved_image(path,stamp):
    """Timestamp is caller-provided metadata, not a new physical observation."""
    import cv2
    exact(stamp,FrameStamp)
    data=Path(path).read_bytes()
    image=cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("image decode failed")
    return CapturedFrame.from_array(stamp,image,"saved",stamp.captured_at,stamp.captured_at)


class CameraSource:
    """Synchronous observation adapter; not a hard real-time or safety monitor.

    Backend read may block. Late results are discarded; no bounded blocking
    guarantee is claimed. Live timestamps describe host acquisition only.
    """
    def __init__(self,*,camera_id,resolution,source_epoch,clock=time.monotonic):
        self._template=FrameStamp(camera_id,source_epoch,"template",0,resolution,"template")
        self._clock=clock
        self._backend=None
        self._used=False
        self._seq=0

    def open(self,backend_factory,*,approved):
        # Explicit caller flag is a guard, not an authenticated safety permit.
        if approved is not True or self._used:
            raise RuntimeError("explicit approval and unused source required")
        self._used=True
        backend=backend_factory()
        try:
            if not backend.isOpened():
                raise RuntimeError("camera open failed")
        except Exception:
            backend.release()
            raise
        self._backend=backend

    def capture(self,*,environment_revision,deadline):
        text(environment_revision)
        if self._backend is None:
            raise RuntimeError("source not open")
        deadline=finite(deadline)
        start=finite(self._clock())
        if start>=deadline:
            raise TimeoutError("capture deadline")
        try:
            ok,image=self._backend.read()
            end=finite(self._clock())
            if ok is not True or not start<=end<deadline:
                raise RuntimeError("failed or late capture")
            self._seq+=1
            stamp=FrameStamp(self._template.camera_id,self._template.source_epoch,
                str(self._seq),end,self._template.resolution,environment_revision)
            return CapturedFrame.from_array(stamp,image,"live_unverified",start,end)
        except Exception:
            self.close()
            raise

    def close(self):
        backend,self._backend=self._backend,None
        if backend is not None:
            backend.release()


def opencv_backend(index,backend_code,resolution):
    """Explicit factory; call only in separately authorized live test."""
    import cv2
    if type(index) is not int or index<0 or type(backend_code) is not int:
        raise ValueError("explicit camera index and backend required")
    w,h=resolution
    if any(type(x) is not int or x<=0 for x in (w,h)):
        raise ValueError("invalid requested resolution")
    cap=cv2.VideoCapture(index,backend_code)
    try:
        if not cap.isOpened():
            raise RuntimeError("camera open failed")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT,h)
        return cap
    except Exception:
        cap.release()
        raise
