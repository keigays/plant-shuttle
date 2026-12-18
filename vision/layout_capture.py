"""Frame sources and the background capture worker for the ArUco layout tool.

A live camera is opened only through LiveSource, which needs the explicit
approval flag (the GUI passes it only when started with --live-approved).
Only the worker thread touches the device; the GUI sends focus requests
through a queue and reads the latest processed frame.
"""
import queue
import threading
import time
from pathlib import Path
import numpy as np
from .aruco_monitor_live import DiagnosticCapture

RESOLUTIONS = ((3840, 2160), (2560, 1440), (1920, 1080), (1280, 720), (640, 480))
BACKENDS = ("msmf", "dshow")


def read_image(path):
    """BGR image from a path that may contain non-ASCII characters."""
    import cv2
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"画像を読めません: {Path(path).name}")
    return image


class LiveSource:
    mode = "live"

    def __init__(self, index, *, approved, backend="msmf", width=3840, height=2160,
                 fourcc=None):
        import cv2
        if approved is not True:
            raise PermissionError("カメラ起動には --live-approved での起動が必要です")
        if type(index) is not int or index < 0:
            raise ValueError("カメラ番号は0以上の整数です")
        if backend not in BACKENDS:
            raise ValueError("取得方式は msmf か dshow です")
        api = cv2.CAP_MSMF if backend == "msmf" else cv2.CAP_DSHOW
        self.cap = DiagnosticCapture(lambda: cv2.VideoCapture(index, api), live=True,
                                     approved=True, width=width, height=height,
                                     fourcc=fourcc, backend=backend)
        self.description = f"カメラ{index}（{backend}）"

    def read(self):
        return self.cap.read()

    def metadata(self, frame):
        return self.cap.metadata(frame)

    def focus(self, *, auto, value=None):
        return self.cap.focus(auto=auto, value=value)

    def close(self):
        self.cap.close()


class VideoSource:
    mode = "saved"

    def __init__(self, path):
        import cv2
        path = Path(path)
        self.cap = DiagnosticCapture(lambda: cv2.VideoCapture(str(path)), live=False)
        self.description = f"動画 {path.name}"

    def read(self):
        return self.cap.read()

    def metadata(self, frame):
        return self.cap.metadata(frame)

    def close(self):
        self.cap.close()


class ImageSource:
    """A still image processed repeatedly (stability then reflects the detector only)."""
    mode = "saved"

    def __init__(self, path, *, interval=0.2):
        self.frame = read_image(path)
        self.interval = interval
        self.description = f"画像 {Path(path).name}"

    def read(self):
        time.sleep(self.interval)
        return self.frame.copy()

    def metadata(self, frame):
        return {"source": "saved_image", "actual_resolution": [frame.shape[1], frame.shape[0]]}

    def close(self):
        pass


class SyntheticSource:
    mode = "synthetic"

    def __init__(self, frame, *, interval=0.1):
        self.frame = frame
        self.interval = interval
        self.description = "合成データ（実測ではありません）"

    def read(self):
        time.sleep(self.interval)
        return self.frame.copy()

    def metadata(self, frame):
        return {"source": "synthetic_demo", "actual_resolution": [frame.shape[1], frame.shape[0]]}

    def close(self):
        pass


class CaptureWorker:
    """Opens the source, reads, processes; keeps only the latest frame and result."""

    def __init__(self, open_source, session, *, focus=None):
        self.open_source = open_source
        self.session = session
        self.initial_focus = focus
        self.commands = queue.Queue()
        self.lock = threading.Lock()
        self.latest = None
        self.status = "接続中…"
        self.error = None
        self.finished = False
        self.focus_result = None
        self.focus_requested = None
        self.description = ""
        self.mode = None
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self, timeout=5.):
        self._stop.set()
        self.thread.join(timeout)

    def request_focus(self, *, auto, value=None):
        self.commands.put((auto, value))

    def take(self):
        with self.lock:
            item, self.latest = self.latest, None
            return item

    def _apply_focus(self, source, auto, value):
        if not hasattr(source, "focus"):
            return
        try:
            result = source.focus(auto=auto, value=value)
        except ValueError as exc:
            result = {"auto_requested": auto, "error": str(exc)}
        with self.lock:
            self.focus_result = result
            self.focus_requested = None if auto else value

    def _run(self):
        source = None
        try:
            source = self.open_source()
            self.description, self.mode = source.description, source.mode
            if self.initial_focus is not None:
                self._apply_focus(source, False, self.initial_focus)
            self.status = "動作中"
            while not self._stop.is_set():
                while True:
                    try:
                        auto, value = self.commands.get_nowait()
                    except queue.Empty:
                        break
                    self._apply_focus(source, auto, value)
                frame = source.read()
                if frame is None:
                    self.status = "動画の終わりです"
                    break
                meta = source.metadata(frame)
                with self.lock:
                    focus_result = self.focus_result
                result = self.session.process(frame, mode=source.mode, meta=meta,
                                              focus_result=focus_result)
                with self.lock:
                    self.latest = (frame, result)
        except Exception as exc:          # shown in the GUI; the device is released below
            self.error = f"{type(exc).__name__}: {exc}"
            self.status = "停止（エラー）"
        finally:
            if source is not None:
                source.close()
            self.finished = True
            if self.status == "動作中":
                self.status = "停止"
