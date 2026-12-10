"""Resume independent training annotation and export reviewed YOLO labels."""
import argparse
import json
from pathlib import Path
from .dataset_collector import environment,session_path,existing
from .baseline_study import annotate
from .evaluation import read_image
from .collector_core import yolo_text

def main():
    environment()
    p=argparse.ArgumentParser()
    p.add_argument("--session",required=True)
    a=p.parse_args()
    folder=session_path(a.session)
    spec=json.loads((folder/"session.json").read_text(encoding="utf-8"))
    if spec.get("purpose")!="training_candidate": raise ValueError("training session required")
    existing(folder)
    paths=sorted(folder.glob("raw_*.png"))
    labels=folder/"annotations"
    labels.mkdir(exist_ok=True)
    export=folder/"yolo_labels"
    export.mkdir(exist_ok=True)
    for i,path in enumerate(paths,1):
        doc=labels/(path.stem+".json")
        target=export/(path.stem+".txt")
        print(f"{i}/{len(paths)} {path.name}",flush=True)
        if not doc.exists() and not annotate(path,doc): break
        payload=yolo_text(json.loads(doc.read_text(encoding="utf-8")),read_image(path))
        if target.exists():
            if target.read_text(encoding="utf-8")!=payload: raise ValueError("existing label differs")
        else:
            with target.open("x",encoding="utf-8") as f: f.write(payload)
if __name__=="__main__": main()
