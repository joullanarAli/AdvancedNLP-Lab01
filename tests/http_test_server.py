
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time


class TestHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        if self.path == "/success":
            status = 200
            body = b"Successful HTTP test response"

        elif self.path == "/large":
            status = 200
            body = b"A" * 300_000

        elif self.path == "/slow":
            time.sleep(60)
            status = 200
            body = b"Delayed response"

        else:
            status = 404
            body = b"Page not found"

        self.send_response(status)
        self.send_header(
            "Content-Type", "text/plain; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(
        ("127.0.0.1", 8765),
        TestHandler
    )

    print("HTTP test server: http://127.0.0.1:8765")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
