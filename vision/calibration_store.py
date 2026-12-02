"""Versioned candidate-only JSON storage. Never authorizes motion."""
from dataclasses import dataclass, asdict
from pathlib import Path
import hashlib
import json
import os
import tempfile
from .models import CameraIntrinsics, RigidTransform, exact, text
from .calibration import IntrinsicCandidate, external_candidate

@dataclass(frozen=True)
class InstallationCandidate:
    installation_id: str
    environment_revision: str
    arm_id: str
    board_revision: str
    tool_revision: str
    intrinsic: IntrinsicCandidate
    arm_from_board: RigidTransform
    camera_from_board: RigidTransform

    def __post_init__(self):
        for name in ("installation_id","environment_revision","arm_id","board_revision","tool_revision"):
            text(getattr(self,name))
        exact(self.intrinsic,IntrinsicCandidate)
        exact(self.arm_from_board,RigidTransform)
        exact(self.camera_from_board,RigidTransform)
        if self.arm_from_board.revision!=self.intrinsic.intrinsics.calibration_id:
            raise ValueError("calibration revision mismatch")
        external_candidate(self.arm_from_board,self.camera_from_board)

    @property
    def camera_to_arm(self):
        return external_candidate(self.arm_from_board,self.camera_from_board)

def _canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")

def _unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k]=v
    return result

def _decode(raw):
    obj=json.loads(raw,object_pairs_hook=_unique)
    if type(obj) is not dict or set(obj)!={"schema_version","kind","payload","sha256"}:
        raise ValueError("invalid candidate envelope")
    if type(obj["schema_version"]) is not int or obj["schema_version"]!=1 or obj["kind"]!="candidate":
        raise ValueError("unsupported candidate format")
    p=obj["payload"]
    if hashlib.sha256(_canonical(p)).hexdigest()!=obj["sha256"]:
        raise ValueError("candidate digest mismatch")
    p=dict(p)
    i=dict(p.pop("intrinsic"))
    i["intrinsics"]=CameraIntrinsics(**i["intrinsics"])
    i["distortion"]=tuple(i["distortion"])
    p["intrinsic"]=IntrinsicCandidate(**i)
    for key in ("arm_from_board","camera_from_board"):
        p[key]=RigidTransform(**p[key])
    return InstallationCandidate(**p)

def save_candidate(path, candidate):
    """Explicit destination, atomic replacement; never writes an active profile."""
    exact(candidate,InstallationCandidate)
    path=Path(path)
    payload=asdict(candidate)
    raw=_canonical({"schema_version":1,"kind":"candidate","payload":payload,
                    "sha256":hashlib.sha256(_canonical(payload)).hexdigest()})
    _decode(raw)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix=".candidate-",delete=False) as f:
            temp=Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        _decode(temp.read_bytes())
        os.replace(temp,path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()

def load_candidate(path, *, installation_id, environment_revision, camera_id,
                   arm_id, board_revision, tool_revision, calibration_id, resolution):
    c=_decode(Path(path).read_bytes())
    actual=(c.installation_id,c.environment_revision,c.intrinsic.intrinsics.camera_id,
            c.arm_id,c.board_revision,c.tool_revision,c.intrinsic.intrinsics.calibration_id,
            c.intrinsic.intrinsics.resolution)
    expected=(installation_id,environment_revision,camera_id,arm_id,board_revision,
              tool_revision,calibration_id,tuple(resolution))
    if actual!=expected:
        raise ValueError("installation identity or revision mismatch")
    return c
