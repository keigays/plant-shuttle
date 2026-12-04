"""Read-only audit of explicit local YOLO detection dataset splits."""
import argparse
import hashlib
import json
import math
from collections import Counter,defaultdict
from pathlib import Path, PureWindowsPath

def size_distribution(values):
    """Half-open 10px bins, including empty bins, for finite nonnegative sizes."""
    counts=Counter()
    for value in values:
        if not math.isfinite(value) or value<0:
            raise ValueError("invalid size")
        counts[int(value//10)]+=1
    return [{"lower_px":10*i,"upper_px_exclusive":10*(i+1),"count":counts[i]}
            for i in range(max(counts,default=-1)+1)]

def audit(root):
    import cv2
    import numpy as np
    import yaml
    root=Path(root).resolve()
    config=root/"data.yaml"
    if not config.resolve().is_relative_to(root): raise ValueError("config escapes root")
    data=yaml.safe_load(config.read_text(encoding="utf-8-sig"))
    names=data["names"]
    if isinstance(names,list): names=dict(enumerate(names))
    if not isinstance(names,dict) or not names or any(type(k) is not int or not isinstance(v,str) for k,v in names.items()):
        raise ValueError("invalid class map")
    if data.get("nc",len(names))!=len(names): raise ValueError("nc mismatch")
    # Explicit --root is authoritative; never follow the training YAML path.
    report={"names":names,"splits":{},"issues":[],
            "root_policy":"explicit_root_only",
            "yaml_path_ignored":data.get("path") not in (None,"",".")}
    hashes=defaultdict(list)
    for split in ("train","val","test"):
        if split not in data: continue
        # Roboflow exports often use ../train/images relative to a sibling
        # working directory. Resolve only a uniquely existing in-root path.
        value=data[split]
        if not isinstance(value,str): raise ValueError("directory split required")
        p=Path(value)
        if p.is_absolute() or PureWindowsPath(value).drive or PureWindowsPath(value).root:
            raise ValueError("absolute split path unsupported")
        # A single leading ../ is a known export layout alias, not permission
        # to inspect the parent directory. Reject all remaining traversal.
        relative=Path(value.replace("\\","/").removeprefix("../"))
        if ".." in relative.parts or relative.is_absolute():
            raise ValueError("split traversal unsupported")
        candidate=(root/relative).resolve()
        candidates={candidate} if candidate.is_relative_to(root) and candidate.is_dir() else set()
        if len(candidates)!=1: raise ValueError("split directory missing or ambiguous: "+split)
        images=candidates.pop()
        if images.name!="images": raise ValueError("images directory required")
        labels=images.parent/"labels"
        if not labels.resolve().is_relative_to(root): raise ValueError("label path escapes root")
        counts=Counter(); resolutions=Counter(); sizes=defaultdict(list); n=0
        for path in sorted(images.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in (".jpg",".jpeg",".png",".bmp",".webp"): continue
            if not path.resolve().is_relative_to(root): raise ValueError("image path escapes root")
            rel=path.relative_to(root).as_posix()
            n+=1
            raw=path.read_bytes()
            hashes[hashlib.sha256(raw).hexdigest()].append((split,rel))
            im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            if im is None:
                report["issues"].append([split,rel,"decode failure"]); continue
            h,w=im.shape[:2]; resolutions[f"{w}x{h}"]+=1
            label=labels/path.relative_to(images).with_suffix(".txt")
            if not label.resolve().is_relative_to(root): raise ValueError("label escapes root")
            if not label.is_file():
                report["issues"].append([split,rel,"missing label"]); continue
            for line_no,line in enumerate(label.read_text(encoding="utf-8").splitlines(),1):
                if not line.strip(): continue
                try:
                    parts=line.split()
                    if len(parts)!=5: raise ValueError()
                    cls=int(parts[0]); x,y,bw,bh=map(float,parts[1:])
                    if cls not in names or not all(map(math.isfinite,(x,y,bw,bh))) or not (0<bw<=1 and 0<bh<=1 and 0<=x-bw/2<=x+bw/2<=1.000001 and 0<=y-bh/2<=y+bh/2<=1.000001): raise ValueError()
                except ValueError:
                    report["issues"].append([split,rel,f"invalid label line {line_no}"]); continue
                counts[cls]+=1
                sizes[cls].append((bw*w,bh*h,bw*bh,min(bw*w,bh*h)*640/max(w,h)))
        def stats(v):
            return {"min":float(np.min(v)),"median":float(np.median(v)),"max":float(np.max(v))}
        report["splits"][split]={"images":n,"resolutions":dict(resolutions),"labels":dict(counts),
            "box_sizes":{str(k):{name:stats([v[i] for v in vals]) for i,name in enumerate(("width_px","height_px","area_fraction","short_side_at_640_approx_px"))} for k,vals in sizes.items()}}
        pistil_ids=[k for k,v in names.items() if v=="pistil"]
        report["splits"][split]["pistil_short_side_distribution_640_px"]={
            str(k):size_distribution(v[3] for v in sizes[k]) for k in pistil_ids}
    report["cross_split_exact_duplicates"]=[v for v in hashes.values() if len({s for s,_ in v})>1]
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description="Read-only local YOLO dataset audit")
    p.add_argument("--root",required=True,type=Path)
    print(json.dumps(audit(p.parse_args().root),ensure_ascii=False,indent=2,allow_nan=False))
