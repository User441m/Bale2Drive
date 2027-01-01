import base64, hashlib, json, os, threading
from pathlib import Path
import bale2drive as b


def saved():
    if b.CFG_FILE.exists():
        c = json.loads(b.CFG_FILE.read_text("utf-8"))
        return [c["token"], c["chat"]]
    return ["", ""]


def start(token, chat, password):
    b.HOME.mkdir(exist_ok=True)
    old = json.loads(b.CFG_FILE.read_text("utf-8")) if b.CFG_FILE.exists() else {}
    if not chat:
        ids = {str(m["chat"]["id"]) for u in b.api("getUpdates", token=token)
               if (m := u.get("channel_post") or u.get("message"))}
        if len(ids) != 1:
            raise RuntimeError("Enter the channel ID")
        chat = ids.pop()
    same = old.get("chat") == chat
    if not same and b.IDX_FILE.exists():
        b.IDX_FILE.unlink()
    salt = old.get("salt") or base64.b64encode(os.urandom(16)).decode()
    b.cfg, b.password = {"token": token, "chat": chat, "salt": salt}, password
    check = hashlib.sha256(b.key(base64.b64decode(salt))).hexdigest()
    if same and old.get("check") != check:
        raise RuntimeError("Wrong password")
    b.cfg["check"] = check
    b.pull()
    b.save(b.CFG_FILE, b.cfg)
    server = b.ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/{b.Handler.secret}/"
