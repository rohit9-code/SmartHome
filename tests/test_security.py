import http.cookiejar
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        cls.base=f"http://127.0.0.1:{port}"
        code=("from app import main; import uvicorn; from pathlib import Path; "
              f"main.DB=Path({str(Path(cls.tmp.name)/'test.db')!r}); "
              f"uvicorn.run(main.app,host='127.0.0.1',port={port},log_level='error')")
        cls.proc=subprocess.Popen([sys.executable,"-c",code],cwd=Path(__file__).resolve().parents[1],
                                  stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base+"/auth/status",timeout=1).close()
                break
            except OSError:
                if cls.proc.poll() is not None: raise RuntimeError(cls.proc.stderr.read().decode())
                time.sleep(.1)
        else: raise RuntimeError("Server failed to start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.proc.stderr.close()
        cls.tmp.cleanup()

    def client(self):
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, client, path, data=None, csrf=True):
        headers={"Content-Type":"application/json"}
        if csrf: headers["X-HomeOS-Request"]="1"
        req=urllib.request.Request(self.base+path, data=None if data is None else json.dumps(data).encode(),headers=headers)
        try:
            with client.open(req,timeout=5) as res: return res.status,json.load(res)
        except urllib.error.HTTPError as e:
            with e:
                return e.code,json.load(e)

    def test_setup_roles_and_audit(self):
        admin=self.client()
        self.assertEqual(self.call(admin,"/api/state")[0],401)
        creds={"username":"testadmin","password":"a-long-test-password"}
        self.assertEqual(self.call(admin,"/auth/setup",creds,False)[0],403)
        self.assertEqual(self.call(admin,"/auth/setup",creds)[0],200)
        self.assertEqual(self.call(admin,"/auth/setup",creds)[0],409)
        self.assertEqual(self.call(admin,"/api/users",{"username":"testuser","password":"another-long-password","role":"user"})[0],200)
        user=self.client()
        self.assertEqual(self.call(user,"/auth/login",{"username":"testuser","password":"wrong-long-password"})[0],401)
        self.assertEqual(self.call(user,"/auth/login",{"username":"testuser","password":"another-long-password"})[0],200)
        self.assertEqual(self.call(user,"/api/state")[0],200)
        self.assertEqual(self.call(user,"/api/reset",{})[0],403)
        self.assertEqual(self.call(user,"/api/security-audit")[0],403)
        self.assertEqual(self.call(user,"/api/devices/living_light",{"is_on":True})[0],200)
        status,scenes=self.call(user,"/api/scenes")
        self.assertEqual(status,200)
        scene_id=scenes["scenes"][0]["id"]
        self.assertEqual(self.call(user,f"/api/scenes/{scene_id}/apply",{})[0],200)
        self.assertEqual(self.call(user,"/api/scenes",{"name":"Forbidden","devices":{"living_light":True}})[0],403)
        self.assertEqual(self.call(admin,"/api/scenes",{"name":"Invalid","devices":{"unknown":True}})[0],404)
        self.assertEqual(self.call(admin,"/api/scenes",{"name":"My scene","devices":{"living_light":True}})[0],200)
        self.assertEqual(self.call(user,"/auth/logout",{})[0],200)
        self.assertEqual(self.call(user,"/api/state")[0],401)
        status,data=self.call(admin,"/api/security-audit")
        self.assertEqual(status,200)
        self.assertTrue(any(e["actor"]=="testuser" and e["outcome"]==403 for e in data["entries"]))


