"""Pure capture scheduling and label export helpers."""
import math
from .baseline_metrics import validate_labels
from .recognition_diagnostics import CLASSES

INTERVALS=(.5,1.,2.,3.,5.)

class Schedule:
    def __init__(self,target=1000,interval=1,count=0):
        if type(target) is not int or not 1<=target<=10000 or not 0<=count<=target:
            raise ValueError("invalid target/count")
        if interval not in INTERVALS: raise ValueError("invalid interval")
        self.target,self.interval,self.count=target,interval,count
        self.active=False
        self.next_at=None
    def toggle(self,now):
        self.active=not self.active and self.count<self.target
        self.next_at=now if self.active else None
    def pause(self):
        self.active=False
        self.next_at=None
    def change(self,step,now):
        i=INTERVALS.index(self.interval)
        self.interval=INTERVALS[max(0,min(len(INTERVALS)-1,i+step))]
        if self.active: self.next_at=now+self.interval
    def due(self,now):
        return self.active and self.count<self.target and now>=self.next_at
    def saved(self,now):
        if self.count>=self.target: raise ValueError("target reached")
        self.count+=1
        if self.count==self.target: self.pause()
        elif self.active: self.next_at=now+self.interval

def yolo_text(doc,frame):
    truths=validate_labels(doc,frame)
    w,h=frame.stamp.resolution
    lines=[]
    for name,t in truths:
        a,b,c,d=t.box
        lines.append(f"{CLASSES.index(name)} {(a+c)/(2*w):.9f} {(b+d)/(2*h):.9f} {(c-a)/w:.9f} {(d-b)/h:.9f}")
    return "\n".join(lines)+("\n" if lines else "")
