"""Versioned, checksummed calibration candidate files; no active profile."""
from dataclasses import dataclass, asdict
import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
from .models import CameraIntrinsics, RigidTransform, exact, text
from .calibration import IntrinsicCalibration
from .transforms import camera_to_arm


@dataclass(frozen=True)
class InstallationKey:
    installation_id: str
    environment_revision: str
    camera_id: str
    arm_id: str
    board_revision: str
    tool_revision: str
    calibration_id: str

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            text(getattr(self,name))


@dataclass(frozen=True)
class CalibrationCandidate:
    key: InstallationKey
    intrinsic: IntrinsicCalibration
    arm_from_board: RigidTransform
    camera_from_board: RigidTransform

    def __post_init__(self):
        exact(self.key,InstallationKey)
        exact(self.intrinsic,IntrinsicCalibration)
        exact(self.arm_from_board,RigidTransform)
        exact(self.camera_from_board,RigidTransform)
        i=self.intrinsic.intrinsics
        if (i.camera_id != self.key.camera_id or i.calibration_id != self.key.calibration_id
                or self.arm_from_board.revision != self.key.calibration_id
                or self.camera_from_board.revision != self.key.calibration_id):
            raise ValueError("candidate identity mismatch")
        camera_to_arm(self.arm_from_board,self.camera_from_board)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False,
                      ensure_ascii=False).encode("utf-8")


def _unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k]=v
    return result


def _keys(obj, names):
    if type(obj) is not dict or set(obj)!=set(names.split()):
        raise ValueError("unexpected schema fields")


def _decode(data,expected_key):
    exact(expected_key,InstallationKey)
    envelope=json.loads(data,object_pairs_hook=_unique)
    _keys(envelope,"payload sha256")
    payload=envelope["payload"]
    digest=hashlib.sha256(_canonical(payload)).hexdigest()
    if type(envelope["sha256"]) is not str or not hmac.compare_digest(digest,envelope["sha256"]):
        raise ValueError("candidate checksum mismatch")
    _keys(payload,"schema_version status key intrinsic arm_from_board camera_from_board")
    if type(payload["schema_version"]) is not int or payload["schema_version"]!=1 or payload["status"]!="candidate":
        raise ValueError("unsupported candidate format")
    key=InstallationKey(**payload["key"])
    if key != expected_key:
        raise ValueError("installation or revision mismatch")
    raw=payload["intrinsic"]
    _keys(raw,"intrinsics distortion rms_px source_digest")
    i=IntrinsicCalibration(CameraIntrinsics(**raw["intrinsics"]),
                           raw["distortion"],raw["rms_px"],raw["source_digest"])
    return CalibrationCandidate(key,i,RigidTransform(**payload["arm_from_board"]),
                                RigidTransform(**payload["camera_from_board"]))


def load_candidate(path, *, expected_key):
    """Return only a candidate; a checksum is not authentication or approval."""
    return _decode(Path(path).read_bytes(),expected_key)


def save_candidate(path,candidate):
    """Atomic publication of candidate; no implicit activation or fallback."""
    exact(candidate,CalibrationCandidate)
    path=Path(path)
    payload={"schema_version":1,"status":"candidate",**asdict(candidate)}
    envelope={"payload":payload,"sha256":hashlib.sha256(_canonical(payload)).hexdigest()}
    data=_canonical(envelope)
    _decode(data,candidate.key)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix=".calibration-",delete=False) as f:
            tmp=Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _decode(tmp.read_bytes(),candidate.key)
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
