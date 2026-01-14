import os
import json
import time
import threading
from collections import deque
from datetime import datetime, timezone

from flask import Flask, request, jsonify, render_template, Response

app = Flask(__name__)

MAX_EVENTS = int(os.getenv("MAX_EVENTS", "500"))
STORE_FILE = os.getenv("STORE_FILE", "/data/events.jsonl")

events_lock = threading.Lock()
events = deque(maxlen=MAX_EVENTS)
next_id = 1


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def safe_decode(data: bytes) -> str:
    try:
        return data.decode("utf-8", errors="replace")
    except Exception:
        return repr(data)


def load_existing():
    global next_id
    if not os.path.exists(STORE_FILE):
        return
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                events.append(obj)
                next_id = max(next_id, int(obj.get("id", 0)) + 1)
    except Exception:
        # si fichier corrompu, on repart sans casser le service
        pass


def append_to_store(obj: dict):
    os.makedirs(os.path.dirname(STORE_FILE), exist_ok=True)
    with open(STORE_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/requests")
def api_requests():
    """
    Retourne les événements. Paramètres:
      - after_id: ne retourne que ceux avec id > after_id
      - limit: limite (par défaut 200)
    """
    after_id = request.args.get("after_id", default=0, type=int)
    limit = request.args.get("limit", default=200, type=int)
    limit = max(1, min(limit, 1000))

    with events_lock:
        filtered = [e for e in events if int(e["id"]) > after_id]
        return jsonify(filtered[-limit:])


@app.route("/api/clear", methods=["POST"])
def api_clear():
    global next_id
    with events_lock:
        events.clear()
        next_id = 1
        # on purge aussi le fichier
        try:
            if os.path.exists(STORE_FILE):
                os.remove(STORE_FILE)
        except Exception:
            pass
    return jsonify({"ok": True})


# Le webhook: capture tout chemin après /webhook/ + /webhook racine
@app.route("/webhook", defaults={"subpath": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
@app.route("/webhook/<path:subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
def webhook(subpath):
    global next_id

    raw_body = request.get_data(cache=False)  # bytes
    body_text = safe_decode(raw_body)

    # Tente JSON si possible
    parsed_json = None
    try:
        if request.mimetype and "application/json" in request.mimetype.lower():
            parsed_json = request.get_json(silent=True)
    except Exception:
        parsed_json = None

    event = {
        "id": None,
        "time_utc": utc_now_iso(),
        "method": request.method,
        "path": request.path,
        "subpath": subpath,
        "full_path": request.full_path,
        "remote_addr": request.headers.get("X-Forwarded-For", request.remote_addr),
        "content_type": request.content_type,
        "args": request.args.to_dict(flat=False),
        "form": request.form.to_dict(flat=False),
        "headers": {k: v for k, v in request.headers.items()},
        "body_text": body_text if len(body_text) <= 200_000 else (body_text[:200_000] + "\n...<truncated>"),
        "json": parsed_json,
    }

    with events_lock:
        event["id"] = next_id
        next_id += 1
        events.append(event)
        try:
            append_to_store(event)
        except Exception:
            # pas bloquant
            pass

    # Réponse webhook simple
    return jsonify({"ok": True, "id": event["id"]})


if __name__ == "__main__":
    load_existing()
    app.run(host="0.0.0.0", port=8080, debug=False)
