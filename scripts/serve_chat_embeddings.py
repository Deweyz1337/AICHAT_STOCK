"""Bounded loopback BGE-M3 worker for live Chat R2. Run in embedding-runtime."""
import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
SPEC = {"model_id": "BAAI/bge-m3", "revision": "5617a9f61b028005a4858fdac845db406aefb181",
        "dimension": 1024, "max_sequence_length": 2048, "normalize_embeddings": True,
        "query_prefix": "", "document_prefix": ""}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--model-cache", type=Path, default=ROOT / ".local-run/embedding-model-cache")
    args = parser.parse_args()
    os.environ["HF_HOME"] = str(args.model_cache)
    os.environ["TRANSFORMERS_CACHE"] = str(args.model_cache)
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(4)
    model = SentenceTransformer(SPEC["model_id"], revision=SPEC["revision"],
        cache_folder=str(args.model_cache), local_files_only=True, trust_remote_code=False, device="cpu")
    model.max_seq_length = SPEC["max_sequence_length"]

    @lru_cache(maxsize=128)
    def encode(text):
        return model.encode([text], normalize_embeddings=True, show_progress_bar=False)[0].tolist()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Do not log user queries.

        def reply(self, status, data):
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.reply(200 if self.path == "/health" else 404,
                SPEC if self.path == "/health" else {"error": "not_found"})

        def do_POST(self):
            try:
                if self.path != "/encode":
                    return self.reply(404, {"error": "not_found"})
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 32000:
                    return self.reply(413, {"error": "invalid_length"})
                data = json.loads(self.rfile.read(length))
                text = data.get("text")
                if not isinstance(text, str) or not text.strip() or len(text) > 8000:
                    return self.reply(400, {"error": "invalid_text"})
                self.reply(200, {**SPEC, "embedding": encode(text)})
            except (ValueError, TypeError, AttributeError):
                self.reply(400, {"error": "invalid_request"})

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

    print(json.dumps({"ready": True, **SPEC}), flush=True)
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
