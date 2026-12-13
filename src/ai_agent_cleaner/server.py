import json, os, secrets, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from .catalog import load_catalog
from .cleaner import move_to_trash
from .scanner import scan

TOKEN=secrets.token_urlsafe(32); CATALOG=load_catalog(); FINDINGS={}; LOCK=threading.Lock()
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): print("[web] "+fmt%args)
    def reply(self, data, status=200):
        body=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(body)
    def static(self,name,kind):
        data=resources.read_binary("ai_agent_cleaner.static",name)
        if name=="index.html": data=data.replace(b"__TOKEN__",TOKEN.encode())
        self.send_response(200); self.send_header("Content-Type",kind); self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u=urlparse(self.path)
        if u.path=="/": return self.static("index.html","text/html; charset=utf-8")
        if u.path=="/app.js": return self.static("app.js","text/javascript; charset=utf-8")
        if u.path=="/styles.css": return self.static("styles.css","text/css; charset=utf-8")
        if u.path=="/groups.css": return self.static("groups.css","text/css; charset=utf-8")
        if u.path in ("/favicon.svg", "/favicon.ico"): return self.static("favicon.svg","image/svg+xml")
        if u.path=="/api/agents": return self.reply({"agents":[{"id":a.id,"name":a.name} for a in CATALOG.values()]})
        if u.path=="/api/scan":
            q=parse_qs(u.query); wanted=set(q.get("agent",[])); agents=[a for a in CATALOG.values() if not wanted or a.id in wanted]
            home=Path.home(); roots=[home/"Desktop/devs",home/"Desktop/work",home/"Documents"]
            rows=scan(agents,home,roots,q.get("projects",["0"])[0]=="1"); out=[]
            with LOCK:
                FINDINGS.clear()
                for row in rows:
                    key=secrets.token_hex(8); FINDINGS[key]=row; item=row.as_dict(); item["id"]=key; out.append(item)
            return self.reply({"findings":out,"bytes":sum(x.size for x in rows)})
        self.send_error(404)
    def do_POST(self):
        if self.path!="/api/clean": return self.send_error(404)
        if self.headers.get("X-CSRF-Token")!=TOKEN: return self.reply({"error":"bad token"},403)
        try:
            data=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0")))); ids=data["ids"]
            with LOCK:
                if not ids or any(i not in FINDINGS for i in ids): raise ValueError("Устаревший выбор — запустите сканирование снова")
                selected=[FINDINGS[i] for i in ids]
            trash,moved=move_to_trash(selected,Path.home())
            with LOCK:
                for i in ids: FINDINGS.pop(i,None)
            self.reply({"moved":len(moved),"trash":str(trash)})
        except Exception as exc: self.reply({"error":str(exc)},400)
def main():
    server=ThreadingHTTPServer(("127.0.0.1",8765),Handler); url="http://127.0.0.1:8765"; print(url); threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
