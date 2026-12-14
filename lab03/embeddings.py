MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
REVISION = 'c9745ed1d9f207416be6d2e6f8de32d1f16199bf'
DIMENSIONS = 384

class Embedder:
    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(MODEL, revision=REVISION, device='cpu', trust_remote_code=False)

    def encode(self, texts):
        return self.model.encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False).tolist()
