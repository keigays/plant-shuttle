"""Scriptable virtual backend. All operations are in memory."""
from collections import defaultdict, deque
from threading import Lock, get_ident
from .communication_backend import Evidence, Observation, StopEvidence
from .models import DeviceStatus, DeviceMotion, MotionStatus, Pose, StopSendStatus

class ManualClock:
    def __init__(self, initial=0.0):
        self._time = float(initial)
        self._lock = Lock()

    def __call__(self):
        with self._lock:
            return self._time

    def advance(self, amount):
        if amount < 0:
            raise ValueError("clock cannot go backwards")
        with self._lock:
            self._time += amount

class MockCommunication:
    """Explicit script actions can return malformed values, raise, or wait on test events."""
    def __init__(self, clock):
        self.clock = clock
        self.log = []
        self._scripts = defaultdict(deque)
        self._lock = Lock()
        self.connected = False
        self.pose = Pose(0, 0, 0, 0)
        self.fault = False
        self.motion = DeviceMotion.STOPPED
        self.command_status = {}
        self.independently_stopped = False
        self.unresolved = False

    def script(self, operation, action):
        with self._lock:
            self._scripts[operation].append(action)

    def _run(self, operation, args, default):
        with self._lock:
            self.log.append((operation, get_ident(), args))
            queue = self._scripts[operation]
            action = queue.popleft() if queue else default
        if isinstance(action, Exception):
            raise action
        return action(*args) if callable(action) else action

    def connect(self, session_id, deadline):
        def normal(*_):
            self.connected = True
            return True
        return self._run("connect", (session_id, deadline), normal)

    def observe(self, session_id, deadline):
        def normal(*_):
            status = (DeviceStatus(True, self.pose, self.motion, self.fault)
                      if self.connected else DeviceStatus(False, None, DeviceMotion.UNKNOWN, None))
            return Observation(session_id, self.clock(), status)
        return self._run("observe", (session_id, deadline), normal)

    def submit(self, token, segment, deadline):
        def normal(*_):
            self.command_status[token] = MotionStatus.PENDING
            return True
        return self._run("submit", (token, segment, deadline), normal)

    def completion(self, token, deadline):
        return self._run("completion", (token, deadline),
                         lambda *_: Evidence(token, self.clock(), self.command_status.get(token, MotionStatus.UNKNOWN)))

    def stop(self, session_id, deadline):
        return self._run("stop", (session_id, deadline),
                         lambda *_: StopEvidence(session_id, self.clock(), StopSendStatus.SENT,
                                                 self.independently_stopped, self.unresolved))

    def disconnect(self, deadline):
        """Explicit mock acknowledgement; scripted invalid responses stay invalid."""
        def normal(*_):
            self.connected = False
            return True
        return self._run("disconnect", (deadline,), normal)
