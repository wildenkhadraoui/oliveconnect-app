from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs, unquote
import json, mimetypes, os
import threading
from . import api, config, database, security
from .basex_identity import BaseXIdentityStore

MAX_BODY = 2_100_000
_SYNC_STOP = threading.Event()


def _sync_periodically():
    """Charge les simulateurs périodiquement; une panne n'arrête jamais HTTP."""
    def cycle():
        for endpoint, kind in (("/api/xml/sync/weather","weather"),("/api/xml/sync/maturity","maturity"),("/api/xml/sync/mill-capacity","capacity")):
            try:
                if config.STORAGE_BACKEND == "basex":
                    row=next((item for item in BaseXIdentityStore().users()
                              if item["role"]=="admin" and item["active"]),None)
                else:
                    with database.connect() as db:
                        row=db.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
                system_user={"id":row["id"] if row else None,"role":"admin"}
                api.handle("POST",endpoint,{}, {}, {},system_user,"")
            except Exception as exc:
                print(f"Synchronisation automatique {kind} refusée : {exc}")
    cycle()
    while not _SYNC_STOP.is_set():
        try:
            if config.STORAGE_BACKEND == "basex":
                settings=BaseXIdentityStore().settings()
                minutes=max(1,int(float(settings.get("import_frequency_minutes",30))))
            else:
                with database.connect() as db:
                    row=db.execute("SELECT value FROM settings WHERE key='import_frequency_minutes'").fetchone()
                minutes=max(1,int(float(row["value"]))) if row else 30
        except Exception:
            minutes=30
        if _SYNC_STOP.wait(minutes*60): break
        cycle()

class Handler(BaseHTTPRequestHandler):
    server_version = "OliveConnect/1.0"
    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args))

    def _cookies(self):
        jar=SimpleCookie()
        try: jar.load(self.headers.get("Cookie",""))
        except Exception: pass
        return {k:v.value for k,v in jar.items()}

    def _respond(self,status,payload,content_type="application/json; charset=utf-8",extra=None):
        if isinstance(payload,api.XMLResponse):
            content_type="application/xml; charset=utf-8"
            data=str(payload).encode("utf-8")
        elif isinstance(payload,(dict,list)):
            data=json.dumps(payload,ensure_ascii=False,default=str).encode("utf-8")
        elif isinstance(payload,str): data=payload.encode("utf-8")
        else: data=payload
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Cache-Control","no-store")
        if extra:
            for key,value in extra: self.send_header(key,value)
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self):
        length=int(self.headers.get("Content-Length","0"))
        if length<0 or length>MAX_BODY: raise api.APIError(413,"Corps de requête trop volumineux.")
        if not length: return {}
        try: return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception: raise api.APIError(400,"JSON invalide.")

    def _static(self,path):
        mapping={"/":("index.html","text/html; charset=utf-8"),
                 "/index.html":("index.html","text/html; charset=utf-8"),
                 "/app.js":("app.js","text/javascript; charset=utf-8"),
                 "/styles.css":("styles.css","text/css; charset=utf-8")}
        if path not in mapping: return False
        name,ctype=mapping[path]
        file=config.FRONTEND_DIR/name
        try: data=file.read_bytes()
        except OSError: self._respond(404,"Fichier UI indisponible.","text/plain; charset=utf-8"); return True
        self._respond(200,data,ctype,[("Content-Security-Policy",
            "default-src 'self'; script-src 'self' https://unpkg.com; style-src 'self' 'unsafe-inline' https://unpkg.com; img-src 'self' data: https://*.tile.openstreetmap.org https://server.arcgisonline.com; connect-src 'self'; font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'")])
        return True

    def _handle(self):
        parsed=urlparse(self.path)
        path=unquote(parsed.path)
        if not path.startswith("/api/"):
            if self.command=="GET" and self._static(path): return
            self._respond(404,{"error":"Page introuvable."}); return
        cookies=self._cookies()
        token=cookies.get("oc_session","")
        user=security.resolve_session(token)
        body=self._json_body() if self.command not in ("GET","HEAD") else {}
        if self.command in ("POST","PUT","PATCH","DELETE") and user:
            expected=user["csrf_token"]
            supplied=self.headers.get("X-CSRF-Token","")
            if not supplied or not __import__("hmac").compare_digest(expected,supplied):
                raise api.APIError(403,"Jeton CSRF invalide.")
        result=api.handle(self.command,path,parse_qs(parsed.query),body,self.headers,user,token)
        extra=[]
        if path=="/api/auth/login" and result.get("token"):
            session=result.pop("token")
            secure="; Secure" if config.COOKIE_SECURE else ""
            extra.append(("Set-Cookie",f"oc_session={session}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200{secure}"))
        if path=="/api/auth/logout":
            extra.append(("Set-Cookie","oc_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"))
        status=201 if path in ("/api/registration-requests","/api/orchards","/api/harvests","/api/alerts","/api/tours","/api/resources") and self.command=="POST" else 200
        self._respond(status,result,extra=extra)

    def do_GET(self):
        try: self._handle()
        except api.APIError as e: self._respond(e.status,e.payload)
        except PermissionError as e: self._respond(401,{"error":str(e)})
        except Exception as e:
            print("Request failed:",repr(e)); self._respond(500,{"error":"Erreur serveur inattendue."})

    def do_POST(self):
        self._mutate()
    def do_PUT(self):
        self._mutate()
    def do_PATCH(self):
        self._mutate()
    def do_DELETE(self):
        self._mutate()
    def _mutate(self):
        try: self._handle()
        except api.APIError as e: self._respond(e.status,e.payload)
        except PermissionError as e: self._respond(403,{"error":str(e)})
        except Exception as e:
            print("Request failed:",repr(e)); self._respond(500,{"error":"Erreur serveur inattendue."})

def main():
    database.initialize()
    if config.DEMO_MODE:
        security.ensure_demo_user()
    httpd=ThreadingHTTPServer((config.HOST,config.PORT),Handler)
    if config.AUTO_SYNC:
        threading.Thread(target=_sync_periodically,name="oliveconnect-xml-sync",daemon=True).start()
    print(f"OliveConnect prêt sur http://{config.HOST}:{config.PORT}")
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally: httpd.server_close()

if __name__=="__main__": main()
