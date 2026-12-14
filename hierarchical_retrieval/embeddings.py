import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
DIMENSIONS = 384


class Embedder:
    def __init__(self):
        print(
            "[EMBEDDER] Importing torch",
            file=sys.stderr,
            flush=True
        )

        import torch

        torch.set_num_threads(1)

        print(
            "[EMBEDDER] Importing SentenceTransformer",
            file=sys.stderr,
            flush=True
        )

        from sentence_transformers import SentenceTransformer

        print(
            "[EMBEDDER] Loading cached model",
            file=sys.stderr,
            flush=True
        )

        self.model = SentenceTransformer(
            MODEL,
            revision=REVISION,
            device="cpu",
            trust_remote_code=False,
            local_files_only=True
        )

        print(
            "[EMBEDDER] Model ready",
            file=sys.stderr,
            flush=True
        )

    def encode(self, texts):
        return self.model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=16,
            show_progress_bar=False
        ).tolist()

class IsolatedEmbedder:
    """One bounded standalone inference process per batch, with file IPC."""
    def encode(self, texts):
        import json
        import subprocess
        import tempfile
        from pathlib import Path

        if not texts:
            return []
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='lab03-embedding-') as tmp:
            request = Path(tmp) / 'request.json'
            response = Path(tmp) / 'response.json'
            log = Path(tmp) / 'worker.log'
            request.write_text(json.dumps(texts, ensure_ascii=False), encoding='utf-8')
            env = dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', TOKENIZERS_PARALLELISM='false')
            try:
                with log.open('wb') as output:
                    result = subprocess.run([sys.executable, '-u', '-m', 'hierarchical_retrieval.embedding_worker',
                                             str(request), str(response)], cwd=root, env=env,
                                            stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                            timeout=75, close_fds=True)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError('Embedding worker timed out: ' + log.read_text(encoding='utf-8', errors='replace')[-2000:]) from exc
            if result.returncode or not response.is_file():
                raise RuntimeError('Embedding worker failed: ' + log.read_text(encoding='utf-8', errors='replace')[-2000:])
            vectors = json.loads(response.read_text(encoding='utf-8'))
            if len(vectors) != len(texts):
                raise ValueError('Embedding batch length mismatch')
            return vectors
