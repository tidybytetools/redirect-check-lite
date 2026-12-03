import http.server, threading


class Site:
    """A tiny local website. routes: path -> (status, headers). {base} in a header value becomes the site address."""

    def __init__(self, routes):
        self.routes = routes
        site = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(s, *a):
                pass

            def _do(s):
                code, headers = site.routes.get(s.path.split("?")[0], (404, {}))
                body = b"hello" if code == 200 else b""
                s.send_response(code)
                for k, v in headers.items():
                    s.send_header(k, v.replace("{base}", site.url))
                s.send_header("Content-Length", str(len(body)))
                s.send_header("Connection", "close")
                s.end_headers()
                if s.command != "HEAD":
                    s.wfile.write(body)

            do_GET = do_HEAD = _do

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


ROUTES = {
    "/old-a": (301, {"Location": "{base}/new-a"}),
    "/new-a": (200, {}),
    "/old-b": (302, {"Location": "{base}/new-b"}),
    "/new-b": (200, {}),
    "/old-c": (301, {"Location": "{base}/mid"}),
    "/mid": (301, {"Location": "{base}/new-c"}),
    "/new-c": (200, {}),
    "/old-d": (301, {"Location": "{base}/wrong"}),
    "/wrong": (200, {}),
    "/new-d": (200, {}),
    "/gone": (404, {}),
    "/loop1": (301, {"Location": "{base}/loop2"}),
    "/loop2": (301, {"Location": "{base}/loop1"}),
    "/old-e": (301, {"Location": "{base}/broken"}),
    "/broken": (500, {}),
    "/new-e": (200, {}),
    "/busy-old": (429, {"Retry-After": "0"}),
    "/old-f": (301, {"Location": "{base}/busy-new"}),
    "/busy-new": (503, {"Retry-After": "0"}),
}
