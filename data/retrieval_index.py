"""Open the persistent local retrieval index."""

import os
from pathlib import Path

INDEX_DIR = Path(__file__).resolve().parent / "rag_index"
_client = None

def client():
    global _client
    if _client is None:
        os.environ.setdefault('ANONYMIZED_TELEMETRY','False')
        import chromadb
        from chromadb.config import Settings
        _client=chromadb.PersistentClient(path=str(INDEX_DIR),settings=Settings(anonymized_telemetry=False))
    return _client
