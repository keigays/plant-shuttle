"""Offline evaluation of saved marker observations and independently measured points."""
import argparse
import json
from pathlib import Path
from .models import GeometryLimits
from .xyz_evaluation import load_snapshot,assess

def main():
    p=argparse.ArgumentParser()
    for key in ("session","intrinsics","measurements"):
        p.add_argument("--"+key,type=Path,required=True)
    for key in GeometryLimits.__dataclass_fields__:
        p.add_argument("--"+key.replace("_","-"),type=float,required=True)
    p.add_argument("--roundtrip-limit-px",type=float,required=True)
    a=p.parse_args()
    limits=GeometryLimits(**{key:getattr(a,key) for key in GeometryLimits.__dataclass_fields__})
    result=assess(load_snapshot(a.session,"A",a.intrinsics),load_snapshot(a.session,"B",a.intrinsics),
        json.loads(a.measurements.read_text(encoding="utf-8-sig")),limits=limits,roundtrip=a.roundtrip_limit_px)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
