from __future__ import annotations
import csv, io, sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from .automation import Automation, Engine
from .security import Security
from .security_routes import install
from .scenes import install_scenes

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "smart_home.db"
STATIC = ROOT / "static"
app = FastAPI(title="HomeOS Smart Home Simulator", version="4.0.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

sensors = {"temperature": 24.0, "motion": False, "is_dark": True}
rules = {"auto_lights": False, "temperature_control": False, "security_mode": False}

def utcnow(): return datetime.now(timezone.utc)
def iso(): return utcnow().isoformat()
@contextmanager
def dbconn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def init_db():
    with dbconn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS devices(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, room TEXT NOT NULL, kind TEXT NOT NULL,
          is_on INTEGER NOT NULL DEFAULT 0, watts REAL NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL, created_at TEXT NOT NULL,
          device_id TEXT, is_on INTEGER)""")
        c.execute("""CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(events)")}
        if "device_id" not in cols: c.execute("ALTER TABLE events ADD COLUMN device_id TEXT")
        if "is_on" not in cols: c.execute("ALTER TABLE events ADD COLUMN is_on INTEGER")
        if c.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 0:
            seed = [
              ("living_light","Living Room Light","Living Room","light",0,12),
              ("bedroom_light","Bedroom Light","Bedroom","light",0,10),
              ("kitchen_light","Kitchen Light","Kitchen","light",0,14),
              ("living_fan","Living Room Fan","Living Room","fan",0,65),
              ("bedroom_ac","Bedroom AC","Bedroom","ac",0,1200),
              ("front_door","Front Door Lock","Entrance","lock",0,0),
              ("security_alarm","Security Alarm","Entrance","alarm",0,8)]
            c.executemany("INSERT INTO devices VALUES(?,?,?,?,?,?,?)",
                          [(a,b,d,e,f,g,iso()) for a,b,d,e,f,g in seed])
            c.execute("INSERT INTO events(message,created_at) VALUES(?,?)",
                      ("HomeOS initialized.", iso()))
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('tariff_per_kwh','8.0')")

class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class DevicePayload(StrictPayload):
    is_on: bool
class SensorPayload(StrictPayload):
    temperature: float = Field(ge=10, le=40)
    motion: bool
    is_dark: bool
class RulePayload(StrictPayload):
    auto_lights: bool
    temperature_control: bool
    security_mode: bool
class TariffPayload(StrictPayload):
    tariff_per_kwh: float = Field(gt=0, le=1000)

def log(message, device_id=None, is_on=None):
    with dbconn() as c:
        c.execute("INSERT INTO events(message,created_at,device_id,is_on) VALUES(?,?,?,?)",
                  (message, iso(), device_id, None if is_on is None else int(is_on)))

def devices():
    with dbconn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM devices ORDER BY room,name")]

def change_device(device_id, enabled, reason="Manual control"):
    with dbconn() as c:
        row = c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if not row: raise HTTPException(404, "Device not found")
        if bool(row["is_on"]) != bool(enabled):
            c.execute("UPDATE devices SET is_on=?,updated_at=? WHERE id=?",
                      (int(enabled), iso(), device_id))
            c.execute("INSERT INTO events(message,created_at,device_id,is_on) VALUES(?,?,?,?)",
                      (f"{row['name']} turned {'ON' if enabled else 'OFF'} — {reason}",
                       iso(), device_id, int(enabled)))
        return dict(c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone())

def apply_rules():
    if rules["auto_lights"]:
        target = sensors["motion"] and sensors["is_dark"]
        for did in ("living_light", "bedroom_light", "kitchen_light"):
            change_device(did, target, "Motion + darkness automation")
    if rules["temperature_control"]:
        change_device("bedroom_ac", sensors["temperature"] >= 28, "Temperature automation")
    if rules["security_mode"]:
        change_device("security_alarm", sensors["motion"], "Security mode")

def get_tariff():
    with dbconn() as c:
        row = c.execute("SELECT value FROM settings WHERE key='tariff_per_kwh'").fetchone()
    return float(row["value"]) if row else 8.0

def parse_dt(s):
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def period_bounds(period):
    now = utcnow()
    today = now.date()
    if period == "day":
        start_date, end_date = today, today
    elif period == "week":
        start_date, end_date = today - timedelta(days=6), today
    elif period == "month":
        start_date, end_date = today.replace(day=1), today
    else:
        raise HTTPException(400, "period must be day, week, or month")
    start = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    return start, now, start_date, end_date

def calculate_analytics(period):
    start, end, start_date, end_date = period_bounds(period)
    devs = devices()
    with dbconn() as c:
        before = c.execute("""SELECT e.device_id,e.is_on FROM events e
          JOIN (SELECT device_id,MAX(id) AS last_id FROM events
                WHERE device_id IS NOT NULL AND created_at < ? GROUP BY device_id) x
          ON e.id=x.last_id""", (start.isoformat(),)).fetchall()
        changes = c.execute("""SELECT device_id,is_on,created_at FROM events
          WHERE device_id IS NOT NULL AND created_at >= ? AND created_at <= ?
          ORDER BY id""", (start.isoformat(), end.isoformat())).fetchall()
    state = {d["id"]: False for d in devs}
    for r in before:
        if r["is_on"] is not None: state[r["device_id"]] = bool(r["is_on"])
    events_by_device = {d["id"]: [] for d in devs}
    for r in changes:
        if r["device_id"] in events_by_device and r["is_on"] is not None:
            events_by_device[r["device_id"]].append((parse_dt(r["created_at"]), bool(r["is_on"])))
    day_count = (end_date - start_date).days + 1
    labels = [(start_date + timedelta(days=i)).strftime("%b %d") for i in range(day_count)]
    totals = [0.0] * day_count
    room_totals = {}
    per_device = []
    for d in devs:
        cursor, on, kwh = start, state[d["id"]], 0.0
        daily = [0.0] * day_count
        for changed, new_state in events_by_device[d["id"]]:
            changed = min(max(changed, start), end)
            if on and changed > cursor:
                t = cursor
                while t < changed:
                    idx = min(day_count - 1, max(0, (t.date() - start_date).days))
                    boundary = min(changed, datetime.combine(t.date()+timedelta(days=1),
                                    datetime.min.time(), tzinfo=timezone.utc))
                    energy = d["watts"] * (boundary-t).total_seconds()/3600000
                    daily[idx] += energy; kwh += energy; t = boundary
            cursor, on = changed, new_state
        if on and end > cursor:
            t = cursor
            while t < end:
                idx = min(day_count - 1, max(0, (t.date() - start_date).days))
                boundary = min(end, datetime.combine(t.date()+timedelta(days=1),
                                datetime.min.time(), tzinfo=timezone.utc))
                energy = d["watts"] * (boundary-t).total_seconds()/3600000
                daily[idx] += energy; kwh += energy; t = boundary
        for i, v in enumerate(daily): totals[i] += v
        room_totals[d["room"]] = room_totals.get(d["room"], 0.0) + kwh
        per_device.append({"id": d["id"], "name": d["name"], "room": d["room"],
                           "watts": d["watts"], "kwh": round(kwh, 5)})
    total = sum(totals)
    tariff = get_tariff()
    rooms = [{"room": k, "kwh": round(v,5), "estimated_cost": round(v*tariff,2)}
             for k,v in sorted(room_totals.items(), key=lambda x:x[1], reverse=True)]
    return {"period": period, "labels": labels, "daily_kwh": [round(x,5) for x in totals],
            "total_kwh": round(total,5), "tariff_per_kwh": tariff,
            "estimated_cost": round(total*tariff,2), "devices": sorted(per_device,key=lambda x:x["kwh"],reverse=True),
            "rooms": rooms}

def recommendations(a):
    tips=[]
    active=[d for d in devices() if d["is_on"] and d["watts"]>0]
    if any(d["kind"]=="ac" and d["is_on"] for d in active):
        tips.append("Consider setting the AC to 24–26°C and using a timer when the room is unoccupied.")
    if any(d["kind"]=="light" and d["is_on"] for d in active):
        tips.append("Turn off lights in rooms that are not occupied; enable motion-based lighting where appropriate.")
    if a["total_kwh"] > 10:
        tips.append("Your estimated usage for this period is above 10 kWh. Review high-consumption appliances.")
    if not tips:
        tips.append("Your simulated usage is currently low. Keep switching off devices when they are not needed.")
    top=a["devices"][0] if a["devices"] else None
    if top and top["kwh"] > 0:
        tips.append(f"{top['name']} is the highest estimated consumer in this period ({top['kwh']} kWh).")
    return tips

engine = Engine(dbconn, devices, change_device, sensors, log)

@app.on_event("startup")
def startup():
    init_db()
    security.init()
    init_scenes()
    engine.start()

@app.on_event("shutdown")
def shutdown(): engine.close()

@app.get("/")
def home(): return FileResponse(STATIC/"index.html")

@app.get("/api/state")
def state():
    ds=devices()
    with dbconn() as c:
        events=[dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 20")]
    return {"devices":ds,"sensors":sensors,"rules":rules,
            "total_watts":sum(d["watts"] for d in ds if d["is_on"]),
            "active_count":sum(bool(d["is_on"]) for d in ds),"events":events,
            "tariff_per_kwh":get_tariff()}

@app.post("/api/devices/{device_id}")
def update_device(device_id:str, payload:DevicePayload):
    return change_device(device_id,payload.is_on)

@app.post("/api/sensors")
def update_sensors(payload:SensorPayload):
    sensors.update(payload.model_dump()); apply_rules()
    log(f"Sensors updated: {sensors['temperature']:.1f}°C, motion={'yes' if sensors['motion'] else 'no'}, dark={'yes' if sensors['is_dark'] else 'no'}")
    return {"sensors":sensors}

@app.post("/api/rules")
def update_rules(payload:RulePayload):
    rules.update(payload.model_dump()); log("Automation rules updated."); apply_rules()
    return {"rules":rules}

@app.get("/api/analytics")
def analytics(period:str=Query("week",pattern="^(day|week|month)$")):
    return calculate_analytics(period)

@app.get("/api/recommendations")
def get_recommendations(period:str=Query("month",pattern="^(day|week|month)$")):
    return {"recommendations":recommendations(calculate_analytics(period))}

@app.get("/api/settings")
def settings(): return {"tariff_per_kwh":get_tariff()}

@app.post("/api/settings")
def update_settings(payload:TariffPayload):
    with dbconn() as c:
        c.execute("INSERT INTO settings(key,value) VALUES('tariff_per_kwh',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (str(payload.tariff_per_kwh),))
    log(f"Electricity tariff updated to ₹{payload.tariff_per_kwh:.2f}/kWh")
    return settings()

@app.get("/api/events")
def event_history(period:str=Query("day",pattern="^(day|week|month)$")):
    start, end, _, _ = period_bounds(period)
    with dbconn() as c:
        rows=[dict(r) for r in c.execute("SELECT * FROM events WHERE created_at>=? AND created_at<=? ORDER BY id DESC LIMIT 500",
                                         (start.isoformat(),end.isoformat()))]
    return {"period":period,"events":rows}

@app.get("/api/analytics/export")
def export_analytics(period:str=Query("month",pattern="^(day|week|month)$")):
    a=calculate_analytics(period)
    out=io.StringIO()
    writer=csv.writer(out)
    writer.writerow(["Period",period]); writer.writerow(["Device","Room","Rated watts","Estimated kWh","Estimated cost (INR)"])
    for d in a["devices"]:
        writer.writerow([d["name"],d["room"],d["watts"],d["kwh"],round(d["kwh"]*a["tariff_per_kwh"],2)])
    writer.writerow([]); writer.writerow(["Total kWh",a["total_kwh"]])
    writer.writerow(["Tariff INR/kWh",a["tariff_per_kwh"]])
    writer.writerow(["Estimated total cost INR",a["estimated_cost"]])
    return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",
        headers={"Content-Disposition":f'attachment; filename="homeos_{period}_energy_report.csv"'})

@app.post("/api/reset")
def reset():
    engine.disable_all()
    sensors.update({"temperature":24.0,"motion":False,"is_dark":True})
    rules.update({"auto_lights":False,"temperature_control":False,"security_mode":False})
    for d in devices(): change_device(d["id"],False,"Simulator reset")
    log("Simulator reset: devices OFF, rules disabled.")
    return {"ok":True}

class EnabledPayload(StrictPayload):
    enabled: bool

@app.get("/api/automations")
def list_automations(): return {"automations":engine.list()}

@app.post("/api/automations")
def create_automation(payload:Automation): return engine.save(payload)

@app.put("/api/automations/{ident}")
def edit_automation(ident:int, payload:Automation): return engine.save(payload, ident)

@app.patch("/api/automations/{ident}")
def toggle_automation(ident:int, payload:EnabledPayload): return engine.toggle(ident, payload.enabled)

@app.delete("/api/automations/{ident}")
def delete_automation(ident:int): return engine.delete(ident)


security = Security(dbconn)
install(app, security, STATIC)



init_scenes = install_scenes(app, dbconn, devices, change_device, log)

