import sys
import torch
import cv2
import ultralytics
import pydobot

print("Python:", sys.version)
print("Pythonの場所:", sys.executable)

print("PyTorch:", torch.__version__)
print("OpenCV:", cv2.__version__)
print("Ultralytics:", ultralytics.__version__)

print("CUDA:", torch.version.cuda)
print("GPU使用可能:", torch.cuda.is_available())

if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))

print("pydobot: インポート成功")