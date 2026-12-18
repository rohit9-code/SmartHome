"""Offline administrator password recovery. Run from the project root."""
import getpass
from . import main
from .security import password_hash

def run():
    username=input("Administrator username: ").strip()
    password=getpass.getpass("New password (12–128 characters): ")
    if not 12 <= len(password) <= 128:
        raise SystemExit("Invalid password length")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match")
    with main.dbconn() as c:
        row=c.execute("SELECT id FROM users WHERE username=? AND role='admin'",(username,)).fetchone()
        if not row: raise SystemExit("Administrator not found")
        c.execute("UPDATE users SET password_hash=?,enabled=1 WHERE id=?",(password_hash(password),row["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?",(row["id"],))
    main.security.audit("local-console","Administrator password reset: "+username,200)
    print("Password updated. Existing sessions for this account were revoked.")

if __name__=="__main__":
    run()
