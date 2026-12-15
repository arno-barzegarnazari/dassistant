"""Tool 4: logging and status. Each run writes one JSON file with every step, its time and any problem."""
import json
import time
from contextlib import contextmanager
from datetime import datetime

import config


class Trace:
    def __init__(self, label, llm=None):
        self.label, self.llm = label, llm
        self.started = datetime.now()
        self.steps, self.warnings = [], []
        self.path = config.RUNS / "traces" / f"{self.started:%Y%m%d-%H%M%S-%f}.json"

    @contextmanager
    def step(self, name):
        entry = {"step": name, "status": "running", "seconds": 0, "note": ""}
        self.steps.append(entry)
        before, start = self._usage(), time.perf_counter()
        try:
            yield entry
            entry["status"] = "ok" if entry["status"] == "running" else entry["status"]
        except BaseException as error:
            entry["status"], entry["note"] = "failed", f"{type(error).__name__}: {error}"[:300]
            raise
        finally:
            after = self._usage()
            entry["seconds"] = round(time.perf_counter() - start, 1)
            entry.update({k: after[k] - before[k] for k in after})
            self.save()

    def warn(self, text):
        self.warnings.append(text)

    def _usage(self):
        return dict(self.llm.usage) if self.llm else {}

    @property
    def seconds(self):
        return round(sum(s["seconds"] for s in self.steps), 1)

    def total(self, key):
        return sum(s.get(key, 0) for s in self.steps)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "label": self.label, "started": self.started.isoformat(timespec="seconds"), "seconds": self.seconds,
            "warnings": self.warnings, "steps": self.steps}, indent=2, ensure_ascii=False), encoding="utf-8")
