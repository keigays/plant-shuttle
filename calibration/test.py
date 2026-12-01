
import numpy as np

data = np.load("camera_params.npz")

print("保存されているデータ名:")
print(data.files)

for key in data.files:
    value = data[key]
    if value.dtype != object:
        print(key, value.shape)
