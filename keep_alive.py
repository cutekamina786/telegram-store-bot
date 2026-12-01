"""
Tiny Flask web server so the bot can run as a Render *Web Service* (free plan).

Render requires a web service to listen on the port given in the PORT
environment variable. This server runs in a background thread while the
Telegram bot keeps polling in the main thread.

Endpoints:
    /        -> "Bot is running"
    /health  -> "OK"   (use this URL in UptimeRobot / cron-job.org)
"""

import logging
import os
import threading

from flask import Flask

# Keep Render logs clean — don't log every uptime-ping request
logging.getLogger("werkzeug").setLevel(logging.WARNING)

_app = Flask(__name__)


@_app.route("/")
def index():
    return "✅ Bot is running!", 200


@_app.route("/health")
def health():
    return "OK", 200


def _run() -> None:
    port = int(os.environ.get("PORT", "10000"))  # Render sets PORT automatically
    _app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def keep_alive() -> None:
    """Start the Flask server in a daemon background thread."""
    thread = threading.Thread(target=_run, name="flask-keep-alive", daemon=True)
    thread.start()
    logging.getLogger(__name__).info(
        "Flask web server started on port %s", os.environ.get("PORT", "10000")
    )
