import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from brokkr.ai.brain import Brain
from brokkr.ai.ollama import Ollama, OllamaError
from brokkr.catalog import Catalog
from brokkr.config import Config
from brokkr.detector import Detector
from brokkr.state import State

from .helpers import FakeApt, TempHome

SEEN: list[dict] = []


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._json(200, {"models": [{"name": "llama3.1:8b"}, {"name": "qwen2.5:7b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        if body["model"] == "missing":
            self._json(404, {"error": "model 'missing' not found"})
            return
        self.send_response(200)
        self.end_headers()
        for piece in ["Use ", "`kismet`", " for wardriving."]:
            self.wfile.write((json.dumps({"message": {"content": piece}, "done": False}) + "\n").encode())
        self.wfile.write(b'{"done": true}\n')

    def _json(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class AITests(TempHome):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _brain(self, url=None):
        cfg = Config()
        cfg.set("ollama_url", url or self.url)
        state = State()
        return Brain(Catalog(), Detector(state, FakeApt()), state, cfg, hardware=lambda: ["u-blox 7 GPS"])

    def test_client_models_and_pick(self):
        cl = Ollama(self.url)
        self.assertTrue(cl.available())
        self.assertEqual(cl.models(), ["llama3.1:8b", "qwen2.5:7b"])
        self.assertEqual(cl.pick_model(""), "qwen2.5:7b")          # preference order
        self.assertEqual(cl.pick_model("llama3.1"), "llama3.1:8b")  # tag-less match

    def test_stream_and_mentions(self):
        brain = self._brain()
        stream, ctx = brain.ask_stream("wardriving with gps", [])
        text = "".join(stream)
        self.assertEqual(text, "Use `kismet` for wardriving.")
        self.assertIn("kismet", [t.name for t in brain.mentions(text, ctx)])
        sent = SEEN[-1]["messages"]
        self.assertEqual(sent[0]["role"], "system")
        self.assertIn("CATALOG CONTEXT", sent[1]["content"])
        self.assertIn("u-blox 7 GPS", sent[1]["content"])
        self.assertIn("authorised", sent[0]["content"].lower())

    def test_http_error_is_reported(self):
        with self.assertRaises(OllamaError) as ctx:
            list(Ollama(self.url).chat_stream("missing", [{"role": "user", "content": "hi"}]))
        self.assertIn("not found", str(ctx.exception))

    def test_offline_fallback(self):
        brain = self._brain(url="http://127.0.0.1:9")  # nothing listens on the discard port
        with self.assertRaises(OllamaError):
            brain.ask_stream("sdr", [])
        reply = brain.offline_answer("decode 433 MHz sensors", "down")
        self.assertTrue(reply.offline)
        self.assertIn("rtl_433", [t.name for t in reply.tools])
        self.assertIn("ollama serve", reply.text)
