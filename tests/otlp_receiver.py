"""Small HTTPS server for test:qemu, stores what the device sends with OTLP.

otlp_receiver.py <port> <certificate> <key> <token> <file>
The content is protobuf. The tests only search for texts in it, so it is not decoded."""
import gzip
import http.server
import ssl
import sys

port, cert, key, token, path = sys.argv[1:]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        good = self.headers.get("Authorization") == "Bearer " + token
        with open(path, "ab") as f:
            f.write(b"\n%s %s\n" % (self.path.encode(), b"token-ok" if good else b"token-wrong") + body)
        self.send_response(200 if good else 401)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(cert, key)
# The handshake belongs to the thread of the connection, a refused one must not stop the server
server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
server.serve_forever()
