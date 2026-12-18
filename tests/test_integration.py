import shutil
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from unittest.mock import patch
from app import main
from app.automation import Automation

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original = main.DB
        main.DB = Path(self.tmp.name) / "test.db"
        if self.original.exists():
            shutil.copy2(self.original, main.DB)
        main.init_db()
        main.engine.init()
        main.engine.disable_all()
        main.sensors.update(temperature=24.0, motion=False, is_dark=True)

    def tearDown(self):
        main.DB = self.original
        main.engine.last.clear()
        self.tmp.cleanup()

    def test_conditions_and_energy(self):
        main.change_device("bedroom_ac", False)
        rule = Automation(name="Cooling", mode="conditions", device_id="bedroom_ac",
            is_on=True, match="all", conditions=[
                {"sensor":"temperature","op":">=","value":28},
                {"sensor":"motion","op":"==","value":True}])
        ident = main.engine.save(rule)["id"]
        main.sensors.update(temperature=30, motion=False)
        main.engine.tick()
        self.assertFalse(next(d for d in main.devices() if d["id"]=="bedroom_ac")["is_on"])
        main.sensors["motion"] = True
        main.engine.tick()
        self.assertTrue(next(d for d in main.devices() if d["id"]=="bedroom_ac")["is_on"])
        self.assertIn("bedroom_ac", [d["id"] for d in main.calculate_analytics("day")["devices"]])
        self.assertTrue(any("Automation: Cooling" in e["message"] for e in main.state()["events"]))
        main.engine.toggle(ident, False)
        main.engine.delete(ident)

    def test_schedule_and_reset(self):
        main.change_device("living_light", False)
        rule = Automation(name="Scheduled light", mode="schedule", device_id="living_light",
                          is_on=True, time=datetime.now().strftime("%H:%M"))
        main.engine.save(rule)
        main.engine.tick()
        self.assertTrue(next(d for d in main.devices() if d["id"]=="living_light")["is_on"])
        main.reset()
        self.assertFalse(any(r["enabled"] for r in main.engine.list()))
        self.assertFalse(any(d["is_on"] for d in main.devices()))

    def test_invalid_condition(self):
        with self.assertRaises(ValueError):
            Automation(name="Invalid", mode="conditions", device_id="living_light",
                is_on=True, conditions=[{"sensor":"motion","op":">","value":True}])

if __name__ == "__main__":
    unittest.main()
