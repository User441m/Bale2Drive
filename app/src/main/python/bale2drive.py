#!/usr/bin/env python3
"""bale2drive: encrypted file storage in a private Bale channel (Windows / Android-Termux)."""
import base64, getpass, hashlib, json, os, secrets, threading, time, uuid, webbrowser
import urllib.request, urllib.error
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CHUNK = 19_000_000  # Bale bots can only download files up to 20 MB
HOME = Path.home() / ".bale2drive"
CFG_FILE, IDX_FILE = HOME / "config.json", HOME / "index.json"
LOCK = threading.Lock()
cfg, password = {}, ""


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)


def api(method, params=None, file=None, token=None):
    token = token or cfg["token"]
    url = f"https://tapi.bale.ai/bot{token}/{method}"
    if file:
        b = uuid.uuid4().hex
        body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                        for k, v in params.items())
        body += (f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{secrets.token_hex(8)}.bin"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode() + file + f"\r\n--{b}--\r\n".encode()
        ctype = f"multipart/form-data; boundary={b}"
    else:
        body, ctype = json.dumps(params or {}).encode(), "application/json"
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, body, {"Content-Type": ctype})
            with urllib.request.urlopen(req, timeout=300) as r:
                res = json.load(r)
            if not res.get("ok"):
                raise RuntimeError(res.get("description", "Bale error"))
            return res["result"]
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or attempt == 3:
                raise RuntimeError(f"{method}: HTTP {e.code} {e.read()[:200]!r}")
        except urllib.error.URLError:
            if attempt == 3:
                raise
        time.sleep(3 * (attempt + 1))


@lru_cache(maxsize=16)
def key(salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)


def encrypt(data):
    salt, nonce = base64.b64decode(cfg["salt"]), os.urandom(12)
    return salt + nonce + AESGCM(key(salt)).encrypt(nonce, data, None)


def decrypt(blob):
    return AESGCM(key(blob[:16])).decrypt(blob[16:28], blob[28:], None)


def upload(data):
    m = api("sendDocument", {"chat_id": cfg["chat"]}, encrypt(data))
    return {"msg": m["message_id"], "file": m["document"]["file_id"]}


def download(file_id):
    path = api("getFile", {"file_id": file_id})["file_path"]
    with urllib.request.urlopen(f"https://tapi.bale.ai/file/bot{cfg['token']}/{path}", timeout=300) as r:
        return decrypt(r.read())


def delete(msg):
    try:
        api("deleteMessage", {"chat_id": cfg["chat"], "message_id": msg})
    except Exception as e:
        print("delete failed:", e)


def pull():
    """Load the index; the pinned message in the channel is the shared copy."""
    local = json.loads(IDX_FILE.read_text("utf-8")) if IDX_FILE.exists() else {"msg": None, "files": {}}
    pin = api("getChat", {"chat_id": cfg["chat"]}).get("pinned_message")
    if pin and pin.get("document") and pin["message_id"] != local["msg"]:
        local = {"msg": pin["message_id"], "files": json.loads(download(pin["document"]["file_id"]))}
        save(IDX_FILE, local)
    return local


def change(fn):
    with LOCK:
        idx = pull()
        result = fn(idx["files"])
        old = idx["msg"]
        save(IDX_FILE, idx)
        new = upload(json.dumps(idx["files"]).encode())
        api("pinChatMessage", {"chat_id": cfg["chat"], "message_id": new["msg"]})
        idx["msg"] = new["msg"]
        save(IDX_FILE, idx)
        if old:
            delete(old)
        return result


PAGE = """<!doctype html><html dir="rtl" lang="fa"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>bale2drive</title>
<style>:root{color-scheme:light dark}body{font-family:Tahoma,sans-serif;max-width:640px;margin:auto;padding:16px}
li{display:flex;gap:8px;padding:10px 0;border-bottom:1px solid #8884}a{flex:1;overflow-wrap:anywhere}ul{padding:0}</style>
<h2>bale2drive</h2><input type="file" id="f" multiple><p id="s"></p><ul id="l"></ul>
<script>
const base=location.pathname, $=id=>document.getElementById(id);
async function call(url,opt){const r=await fetch(base+url,opt);if(!r.ok)throw Error(await r.text());return r}
async function list(){const files=await(await call('list')).json();$('l').replaceChildren(...files.map(x=>{
 const li=document.createElement('li'),a=document.createElement('a'),b=document.createElement('button');
 a.textContent=x.name+' ('+(x.size/1e6).toFixed(1)+' MB)';a.href=base+'get?id='+x.id;b.textContent='حذف';
 b.onclick=async()=>{if(confirm('حذف شود؟'))try{await call('del?id='+x.id,{method:'POST'});await list()}catch(e){$('s').textContent=e.message}};
 li.append(a,b);return li}))}
$('f').onchange=async()=>{try{for(const f of $('f').files){$('s').textContent='در حال آپلود: '+f.name;
 await call('put?name='+encodeURIComponent(f.name),{method:'PUT',body:f})}$('s').textContent='تمام شد';await list()}
 catch(e){$('s').textContent='خطا: '+e.message}$('f').value=''};
list().catch(e=>$('s').textContent=e.message);
</script></html>"""


class Handler(BaseHTTPRequestHandler):
    secret = secrets.token_urlsafe(16)

    def log_message(self, *a):
        pass

    def reply(self, body, ctype="text/plain", code=200):
        body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        url = urlparse(self.path)
        prefix = f"/{self.secret}/"
        if not url.path.startswith(prefix):
            return self.reply("forbidden", code=403)
        route = (self.command, url.path[len(prefix):])
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        started = False
        try:
            if route == ("GET", ""):
                self.reply(PAGE, "text/html")
            elif route == ("GET", "list"):
                with LOCK:
                    files = pull()["files"]
                self.reply(json.dumps([{"id": i, "name": f["name"], "size": f["size"]} for i, f in files.items() if not f.get("dir")]),
                           "application/json")
            elif route == ("PUT", "put"):
                left, parts, size = int(self.headers["Content-Length"]), [], 0
                while left:
                    data = self.rfile.read(min(CHUNK, left))
                    if not data:
                        raise RuntimeError("upload interrupted")
                    parts.append(upload(data))
                    left -= len(data)
                    size += len(data)
                entry = {"name": q["name"], "size": size, "parts": parts}
                change(lambda files: files.update({uuid.uuid4().hex: entry}))
                self.reply("ok")
            elif route == ("GET", "get"):
                with LOCK:
                    f = pull()["files"][q["id"]]
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(f["size"]))
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f["name"]))
                self.end_headers()
                started = True
                for p in f["parts"]:
                    self.wfile.write(download(p["file"]))
            elif route == ("POST", "del"):
                gone = change(lambda files: files.pop(q["id"]))
                for p in gone["parts"]:
                    delete(p["msg"])
                self.reply("ok")
            else:
                self.reply("not found", code=404)
        except Exception as e:
            print("error:", repr(e))
            self.close_connection = True
            if not started:
                self.reply(str(e), code=500)

    do_GET = do_PUT = do_POST = handle_any


def setup():
    token = input("Bot token: ").strip()
    api("getMe", token=token)
    input("Add the bot as admin to a PRIVATE channel, post a message there, then press Enter...")
    chats = {}
    for u in api("getUpdates", token=token):
        m = u.get("channel_post") or u.get("message")
        if m:
            chats[str(m["chat"]["id"])] = m["chat"].get("title", "")
    for cid, title in chats.items():
        print(cid, title)
    return {"token": token, "chat": input("Channel ID: ").strip(),
            "salt": base64.b64encode(os.urandom(16)).decode()}


def main():
    global cfg, password
    HOME.mkdir(mode=0o700, exist_ok=True)
    if CFG_FILE.exists():
        cfg = json.loads(CFG_FILE.read_text("utf-8"))
    else:
        cfg = setup()
        save(CFG_FILE, cfg)
    password = getpass.getpass("Encryption password (cannot be recovered): ")
    salt = base64.b64decode(cfg["salt"])
    check = hashlib.sha256(key(salt)).hexdigest()
    if cfg.setdefault("check", check) != check:
        raise SystemExit("Wrong password")
    save(CFG_FILE, cfg)
    pull()
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    link = f"http://127.0.0.1:8765/{Handler.secret}/"
    print("Open:", link)
    webbrowser.open(link)
    server.serve_forever()


if __name__ == "__main__":
    main()
