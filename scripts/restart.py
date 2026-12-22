import os
import socket
import sys
import urllib.request
from pathlib import Path

folder = Path(os.environ["RESTART_CHECK_DIR"])
port = folder / "port"
if sys.argv[1] == "start":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    import uvicorn
    from app.storage import Store
    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse

    store = Store(folder)
    app = FastAPI(default_response_class=PlainTextResponse)

    @app.get("/")
    def ready():
        return "ok"

    @app.post("/write/{marker}")
    def write(marker: str):
        with store.tx() as db:
            db.run(
                "INSERT INTO devices VALUES('restart','owner','temporary','active',0,4102444800)"
            )
        return store.submit("owner", marker)[0]

    @app.get("/read/{uid}")
    def read(uid: str):
        task = store.get("owner", uid)
        if task["state"] != "unknown":
            raise RuntimeError()
        return task["ref"]

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port.write_text(str(sock.getsockname()[1]))
    uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[sock])
else:
    url = "http://127.0.0.1:" + port.read_text() + "/" + sys.argv[1] + "/" + sys.argv[2]
    req = urllib.request.Request(url, method="GET" if sys.argv[1] == "read" else "POST")
    print(
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        .open(req, timeout=4)
        .read()
        .decode()
    )
