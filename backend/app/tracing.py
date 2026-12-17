import time
from typing import Dict


class TraceLogger:
    def __init__(self):
        self.steps = []
        self.t0 = time.time()

    def log(self, step: str, detail: Dict):
        self.steps.append({"step": step, "detail": detail, "elapsed": round(time.time() - self.t0, 2)})

    def to_dict(self):
        return {"steps": self.steps, "total_elapsed": round(time.time() - self.t0, 2)}
