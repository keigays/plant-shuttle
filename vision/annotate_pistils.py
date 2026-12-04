"""Mouse annotation of saved original images; no model or camera access."""
import argparse
from pathlib import Path
from .evaluation import read_image
from .annotation import Annotation,save_annotation

def run(image, output):
    import cv2
    frame=read_image(image)
    state=Annotation(frame.stamp.resolution)
    w,h=state.resolution
    # A fixed-size canvas avoids ambiguous mouse scaling when resizing a window.
    # Inspect full original resolution with a scrollable crop controlled by W/A/X/D.
    vw,vh=min(w,960),min(h,640)
    ox=oy=0
    window="Independent pistil annotation"
    message="Drag a tight pistil box, then click its center."
    center_click=False
    saved=False

    def point(x,y):
        if not (0<=x<vw and 0<=y<vh):
            raise ValueError("click inside the image area")
        return x+ox,y+oy

    def mouse(event,x,y,flags,param):
        nonlocal message,center_click
        try:
            if event==cv2.EVENT_LBUTTONDOWN:
                p=point(x,y)
                if state.pending is not None:
                    center_click=True
                else:
                    center_click=False
                    state.begin(p)
            elif event==cv2.EVENT_MOUSEMOVE and state.preview is not None:
                state.move(point(x,y))
            elif event==cv2.EVENT_LBUTTONUP:
                if center_click:
                    center_click=False
                    state.center(point(x,y))
                    message="Added. Mark the next visible pistil."
                elif state.preview is not None:
                    state.end(point(x,y))
                    message="Click the independent center inside the box."
        except ValueError as exc:
            center_click=False
            message=str(exc)
            # A drag ending outside the image must not leave a stuck drag.
            if event==cv2.EVENT_LBUTTONUP and state.preview is not None:
                state.undo()

    def canvas():
        import numpy as np
        view=frame.image()[oy:oy+vh,ox:ox+vw].copy()
        def rectangle(box,color):
            a,b,c,d=box
            cv2.rectangle(view,(a-ox,b-oy),(c-ox,d-oy),color,1)
        for i,t in enumerate(state.truths,1):
            rectangle(t.box,(255,210,0))
            x,y=t.center
            cv2.drawMarker(view,(x-ox,y-oy),(0,0,255),cv2.MARKER_CROSS,9,1)
            cv2.putText(view,str(i),(t.box[0]-ox,t.box[1]-oy-3),
                        cv2.FONT_HERSHEY_SIMPLEX,.45,(255,210,0),1)
        if state.preview is not None:
            rectangle(state.preview,(0,255,255))
        if state.pending is not None:
            rectangle(state.pending,(0,255,255))
        panel=np.zeros((vh+112,max(vw,720),3),np.uint8)
        panel[:vh,:vw]=view
        lines=[f"Pistils: {len(state.truths)}   View: {ox},{oy} / {w}x{h}",
               "Drag box; click center; U undo/cancel; W/A/X/D pan",
               "C confirm ALL visible pistils annotated; S save; Q quit",
               ("COMPLETE CONFIRMED" if state.complete else "INCOMPLETE / not saved"),
               message]
        for i,line in enumerate(lines):
            cv2.putText(panel,line,(8,vh+18+i*20),cv2.FONT_HERSHEY_SIMPLEX,.46,(225,225,225),1,cv2.LINE_AA)
        return panel

    cv2.namedWindow(window,cv2.WINDOW_AUTOSIZE)
    try:
        cv2.setMouseCallback(window,mouse)
        while True:
            cv2.imshow(window,canvas())
            key=cv2.waitKey(20)&255
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1:
                break
            key=chr(key).lower()
            try:
                if key=="u":
                    state.undo()
                    center_click=False
                    message="Undone / canceled."
                elif key in ("w","a","d"):
                    if state.preview is not None or state.pending is not None:
                        raise ValueError("finish or cancel box before panning")
                    if key=="w": oy=max(0,oy-200)
                    if key=="a": ox=max(0,ox-200)
                    if key=="d": ox=min(w-vw,ox+200)
                elif key=="x":
                    if state.preview is not None or state.pending is not None:
                        raise ValueError("finish or cancel box before panning")
                    oy=min(h-vh,oy+200)
                elif key=="c":
                    state.confirm_complete()
                    message="Complete confirmed. S saves; edits revoke confirmation."
                elif key=="s":
                    save_annotation(output,state,frame.stamp.frame_id)
                    saved=True
                    print("Saved annotation:",Path(output).name,flush=True)
                    break
            except (ValueError,OSError) as exc:
                message=str(exc)
    finally:
        cv2.destroyAllWindows()
    return saved

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--image",required=True,type=Path)
    p.add_argument("--output-name",required=True)
    a=p.parse_args()
    if not a.output_name.isascii() or not a.output_name.replace("-","").replace("_","").isalnum():
        raise ValueError("simple new output name required")
    root=Path.cwd().resolve()/"my_test_images"
    if root.resolve()!=root or not root.is_dir():
        raise ValueError("local output root required")
    output=root/(a.output_name+".json")
    if output.exists() or output.is_symlink():
        raise FileExistsError("annotation output already exists")
    if not run(a.image,output):
        print("Exited without saving an annotation.")

if __name__=="__main__":
    main()
