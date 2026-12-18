"""Phase 5 room scenes for virtual devices."""
import json
from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict

class ScenePayload(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1,max_length=60)
    description: str = Field(default="",max_length=140)
    color: str = Field(default="violet",pattern="^(violet|amber|teal|blue|rose)$")
    devices: dict[str,bool] = Field(min_length=1,max_length=50)

def install_scenes(app, dbconn, devices, change_device, log):
    def init():
        with dbconn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS scenes(id INTEGER PRIMARY KEY AUTOINCREMENT,data TEXT NOT NULL)")
            if not c.execute("SELECT 1 FROM settings WHERE key='scenes_seeded'").fetchone():
                presets=[
                  dict(name="Evening glow",description="Warm lighting across your home",color="amber",
                       devices={"living_light":True,"bedroom_light":True,"kitchen_light":False}),
                  dict(name="Focus time",description="Bright living room and cooling",color="blue",
                       devices={"living_light":True,"living_fan":True,"bedroom_ac":False}),
                  dict(name="Lights out",description="Switch off room lights and fan",color="violet",
                       devices={"living_light":False,"bedroom_light":False,"kitchen_light":False,"living_fan":False})]
                valid={d["id"] for d in devices()}
                for p in presets:
                    p["devices"]={k:v for k,v in p["devices"].items() if k in valid}
                    if p["devices"]: c.execute("INSERT INTO scenes(data) VALUES(?)",(json.dumps(p),))
                c.execute("INSERT INTO settings(key,value) VALUES('scenes_seeded','1')")

    def validate(p):
        if not p.name.strip(): raise HTTPException(422,"Scene name cannot be blank")
        valid={d["id"] for d in devices()}
        if not set(p.devices).issubset(valid): raise HTTPException(404,"Unknown device")

    def get(ident):
        with dbconn() as c:
            row=c.execute("SELECT data FROM scenes WHERE id=?",(ident,)).fetchone()
        if not row: raise HTTPException(404,"Scene not found")
        return json.loads(row["data"])

    @app.get("/api/scenes")
    def list_scenes():
        with dbconn() as c:
            return {"scenes":[{**json.loads(r["data"]),"id":r["id"]} for r in c.execute("SELECT * FROM scenes ORDER BY id")]}

    @app.post("/api/scenes")
    def create_scene(p:ScenePayload):
        validate(p)
        with dbconn() as c:
            ident=c.execute("INSERT INTO scenes(data) VALUES(?)",(p.model_dump_json(),)).lastrowid
        log("Scene created: "+p.name)
        return {"id":ident}

    @app.put("/api/scenes/{ident}")
    def edit_scene(ident:int,p:ScenePayload):
        validate(p)
        with dbconn() as c:
            if not c.execute("UPDATE scenes SET data=? WHERE id=?",(p.model_dump_json(),ident)).rowcount:
                raise HTTPException(404,"Scene not found")
        log("Scene updated: "+p.name)
        return {"ok":True}

    @app.delete("/api/scenes/{ident}")
    def delete_scene(ident:int):
        with dbconn() as c:
            if not c.execute("DELETE FROM scenes WHERE id=?",(ident,)).rowcount:
                raise HTTPException(404,"Scene not found")
        log("Scene deleted")
        return {"ok":True}

    @app.post("/api/scenes/{ident}/apply")
    def apply_scene(ident:int):
        scene=get(ident)
        for did,on in scene["devices"].items():
            change_device(did,on,"Scene: "+scene["name"])
        log("Scene applied: "+scene["name"])
        return {"ok":True}
    return init
