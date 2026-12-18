import os
from urllib.parse import urlsplit
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from .security import Credentials, NewUser

def install(app, security, static):
    public={"/auth/status","/auth/setup","/auth/login","/login"}
    user_reads={"/api/state","/api/analytics","/api/recommendations","/api/settings",
                "/api/events","/api/analytics/export","/api/automations","/api/scenes"}
    @app.middleware("http")
    async def protect(request: Request, call_next):

        hosts = {
            "localhost",
            "127.0.0.1",
            "::1",
            "smarthome-6c1s.onrender.com"
        }

        if request.url.hostname not in hosts:
            return JSONResponse(
                {"detail": "Host not allowed"},
                status_code=400
            )

        path = request.url.path
        user = security.current(request)
        request.state.user = user
        request.state.actor = user["username"] if user else "anonymous"
        
        if request.url.hostname not in hosts:
            return JSONResponse({"detail":"Host not allowed"},status_code=400)
        path=request.url.path
        user=security.current(request)
        request.state.user=user
        request.state.actor=user["username"] if user else "anonymous"
        response=None
        if path not in public and not path.startswith("/static/"):
            if not user:
                if path=="/" and request.method=="GET":
                    response=RedirectResponse("/login",status_code=303)
                else: response=JSONResponse({"detail":"Sign in required"},status_code=401)
            elif user["role"]!="admin":
                allowed=(request.method=="GET" and (path in user_reads or path=="/" or path=="/auth/me"))
                allowed=allowed or (request.method=="POST" and (path.startswith("/api/devices/") or path=="/auth/logout"))
                if request.method=="POST" and __import__("re").fullmatch(r"/api/scenes/\d+/apply",path): allowed=True
                if not allowed: response=JSONResponse({"detail":"Admin access required"},status_code=403)
        if request.method not in ("GET","HEAD","OPTIONS") and response is None:
            origin=request.headers.get("origin")
            same_origin=not origin or (urlsplit(origin).scheme==request.url.scheme and urlsplit(origin).netloc==request.url.netloc)
            if request.headers.get("x-homeos-request")!="1" or not same_origin:
                response=JSONResponse({"detail":"Invalid request origin or CSRF header"},status_code=403)
        if response is None:
            response=await call_next(request)
        if request.method not in ("GET","HEAD","OPTIONS"):
            # Do not record request bodies or credentials.
            security.audit(request.state.actor, request.method+" "+path, response.status_code)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="same-origin"
        if not path.startswith("/static/"): response.headers["Cache-Control"]="no-store"
        return response

    from fastapi.exceptions import RequestValidationError
    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"detail":[{"loc":list(e["loc"]),"msg":e["msg"],"type":e["type"]} for e in exc.errors()]},status_code=422)

    @app.get("/login",include_in_schema=False)
    def login_page(): return FileResponse(static/"login.html")

    @app.get("/auth/status")
    def status(request:Request):
        return {"configured":security.configured(),"user":security.current(request)}

    @app.get("/auth/me")
    def me(request:Request): return request.state.user

    @app.post("/auth/setup")
    def setup(payload:Credentials, request:Request):
        ident=security.setup(payload)
        request.state.actor=payload.username
        response=JSONResponse({"ok":True})
        security.session(response,ident,request)
        return response

    @app.post("/auth/login")
    def login(payload:Credentials, request:Request):
        request.state.actor=payload.username
        ident=security.login(payload,request.client.host if request.client else "unknown")
        response=JSONResponse({"ok":True})
        security.session(response,ident,request)
        return response

    @app.post("/auth/logout")
    def logout(request:Request):
        security.revoke(request)
        response=JSONResponse({"ok":True})
        response.delete_cookie("homeos_session",path="/")
        return response

    @app.get("/api/users")
    def users(): return {"users":security.users()}

    @app.post("/api/users")
    def create_user(payload:NewUser): return security.create_user(payload)

    @app.get("/api/security-audit")
    def audit(): return {"entries":security.audit_list()}


