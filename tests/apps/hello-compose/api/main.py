"""Test app: counts its visitors in Postgres. The version "broken" never gets healthy."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

with open("/app/version") as f:
    VERSION = f.read().strip()


def database():
    return psycopg.connect("host=/run/postgresql user=hello")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            with database() as db:
                if self.path == "/health":
                    db.execute("SELECT 1")
                    self.answer(500 if VERSION == "broken" else 200, "ok\n")
                elif self.path == "/":
                    visits = db.execute("INSERT INTO visits DEFAULT VALUES RETURNING id").fetchone()[0]
                    self.answer(200, "hello from Python, version %s, visit %d\n" % (VERSION, visits))
                else:
                    self.answer(404, "not found\n")
        except psycopg.Error as error:
            print(error)
            self.answer(503, "no database\n")

    def answer(self, status, text):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())

    def log_request(self, code="-", size="-"):
        # The health check would fill the log
        if self.path != "/health":
            super().log_request(code, size)


with database() as db:
    db.execute("CREATE TABLE IF NOT EXISTS visits (id serial PRIMARY KEY, time timestamptz DEFAULT now())")
print("hello from Python, version", VERSION)
ThreadingHTTPServer(("", 8000), Handler).serve_forever()
