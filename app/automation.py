"""Persistent Phase 3 automation engine for HomeOS."""
import json
import threading
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, model_validator, ConfigDict
from fastapi import HTTPException

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class Condition(StrictModel):
    sensor: Literal["temperature", "motion", "is_dark"]
    op: Literal["<", ">", "<=", ">=", "=="]
    value: float | bool

class Automation(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    mode: Literal["schedule", "conditions"]
    device_id: str
    is_on: bool
    enabled: bool = True
    time: str | None = None
    match: Literal["all", "any"] = "all"
    conditions: list[Condition] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_trigger(self):
        if not self.name.strip():
            raise ValueError("Name cannot be blank")
        if self.mode == "schedule":
            import re
            if not self.time or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", self.time):
                raise ValueError("Use a valid HH:MM time")
        else:
            if not self.conditions:
                raise ValueError("Add at least one condition")
            for c in self.conditions:
                if c.sensor in ("motion", "is_dark"):
                    if c.op != "==" or type(c.value) is not bool:
                        raise ValueError("Boolean sensors require true/false equality")
                elif type(c.value) is bool or not 10 <= c.value <= 40:
                    raise ValueError("Temperature thresholds must be 10–40°C")
        return self

class Engine:
    def __init__(self, dbconn, devices, change_device, sensors, log):
        self.dbconn, self.devices, self.change_device = dbconn, devices, change_device
        self.sensors, self.log = sensors, log
        self.last = {}
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None

    def init(self):
        with self.dbconn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS automations(id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)")

    def list(self):
        with self.dbconn() as c:
            return [{**json.loads(r["data"]), "id":r["id"]} for r in c.execute("SELECT * FROM automations ORDER BY id")]

    def save(self, payload, ident=None):
        if payload.device_id not in {d["id"] for d in self.devices()}:
            raise HTTPException(404, "Device not found")
        data = json.dumps(payload.model_dump())
        with self.lock, self.dbconn() as c:
            if ident is None:
                ident = c.execute("INSERT INTO automations(data) VALUES(?)", (data,)).lastrowid
            elif not c.execute("UPDATE automations SET data=? WHERE id=?", (data, ident)).rowcount:
                raise HTTPException(404, "Automation not found")
            self.last.pop(ident, None)
        self.log(f"Automation saved: {payload.name}")
        return {"id":ident}

    def toggle(self, ident, enabled):
        with self.lock, self.dbconn() as c:
            row = c.execute("SELECT data FROM automations WHERE id=?", (ident,)).fetchone()
            if not row: raise HTTPException(404, "Automation not found")
            data = json.loads(row["data"])
            data["enabled"] = enabled
            c.execute("UPDATE automations SET data=? WHERE id=?", (json.dumps(data), ident))
            self.last.pop(ident, None)
        return {"ok":True}

    def delete(self, ident):
        with self.lock, self.dbconn() as c:
            if not c.execute("DELETE FROM automations WHERE id=?", (ident,)).rowcount:
                raise HTTPException(404, "Automation not found")
            self.last.pop(ident, None)
        return {"ok":True}

    def disable_all(self):
        with self.lock, self.dbconn() as c:
            for row in c.execute("SELECT id,data FROM automations").fetchall():
                data=json.loads(row["data"]); data["enabled"]=False
                c.execute("UPDATE automations SET data=? WHERE id=?", (json.dumps(data),row["id"]))
            self.last.clear()

    def tick(self):
        with self.lock:
            now = datetime.now()
            minute = now.strftime("%Y-%m-%d %H:%M")
            snapshot = self.sensors.copy()
            for r in self.list():
                ident = r["id"]
                key = None
                if r["enabled"]:
                    if r["mode"] == "schedule":
                        if r["time"] == now.strftime("%H:%M"): key = minute
                    else:
                        def matches(c):
                            a, b = snapshot[c["sensor"]], c["value"]
                            return {"<":lambda:a<b, ">":lambda:a>b, "<=":lambda:a<=b,
                                    ">=":lambda:a>=b, "==":lambda:a==b}[c["op"]]()
                        results = [matches(c) for c in r["conditions"]]
                        if (all(results) if r["match"] == "all" else any(results)): key = True
                if key is not None and self.last.get(ident) != key:
                    self.change_device(r["device_id"], r["is_on"], f"Automation: {r['name']}")
                self.last[ident] = key

    def run(self):
        while not self.stop.is_set():
            try: self.tick()
            except Exception:
                import logging
                logging.exception("Automation tick failed")
            self.stop.wait(1)

    def start(self):
        self.init()
        self.stop.clear()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread: self.thread.join(timeout=5)

