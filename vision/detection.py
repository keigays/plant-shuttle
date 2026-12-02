"""YOLO detection boundary. Explicit local model loading; no training."""
from pathlib import Path
from .models import Detection2D, exact, finite, text, vector
from .camera import CapturedFrame


def _names(value):
    if type(value) is list:
        value=dict(enumerate(value))
    if type(value) is not dict or not value:
        raise ValueError("missing model class map")
    for k,v in value.items():
        if type(k) is not int or k<0:
            raise ValueError("invalid class id")
        text(v)
    return dict(value)


class FlowerDetector:
    def __init__(self,model,*,class_name,device,confidence):
        text(class_name)
        text(device)
        if device!="cpu" and not (device.startswith("cuda:") and device[5:].isdigit()):
            raise ValueError("explicit cpu or cuda:N required")
        confidence=finite(confidence)
        if not 0<confidence<=1:
            raise ValueError("invalid confidence")
        names=_names(model.names)
        if list(names.values()).count(class_name)!=1:
            raise ValueError("configured flower class missing or ambiguous")
        self._model=model
        self._names=names
        self._class_name=class_name
        self._device=device
        self._confidence=confidence

    @classmethod
    def from_local_weights(cls,path,*,trusted,**kwargs):
        # PyTorch checkpoints can execute code. Load only trusted local weights.
        if trusted is not True:
            raise ValueError("trusted local checkpoint required")
        path=Path(path)
        if path.suffix.lower()!=".pt" or not path.is_file():
            raise ValueError("local .pt file required")
        from ultralytics import YOLO
        return cls(YOLO(str(path.resolve()),task="detect"),**kwargs)

    def detect(self,frame):
        exact(frame,CapturedFrame)
        results=self._model.predict(source=frame.image().copy(),device=self._device,
            conf=self._confidence,verbose=False,save=False,stream=False)
        if len(results)!=1:
            raise ValueError("expected one result")
        result=results[0]
        if _names(result.names)!=self._names or result.boxes is None:
            raise ValueError("invalid detection response")
        w,h=frame.stamp.resolution
        if tuple(result.orig_shape)!=(h,w):
            raise ValueError("result image shape mismatch")
        detections=[]
        seen=set()
        for n,box in enumerate(result.boxes):
            xy=vector(box.xyxy[0].tolist(),4)
            cls=finite(box.cls[0].item())
            score=finite(box.conf[0].item())
            if not cls.is_integer() or int(cls) not in self._names or not 0<=score<=1:
                raise ValueError("invalid result class/confidence")
            x0,y0,x1,y1=xy
            if not (0<=x0<x1<=w and 0<=y0<y1<=h):
                raise ValueError("out of image bounding box")
            name=self._names[int(cls)]
            if name!=self._class_name or score<self._confidence:
                continue
            if xy in seen:
                raise ValueError("duplicate flower bounding box")
            seen.add(xy)
            detections.append(Detection2D(frame.stamp.frame_id,str(n),name,xy,
                (x0/2+x1/2,y0/2+y1/2),score,"bbox_center"))
        return tuple(detections)
