"""本地字符向量，不下载模型，不向外部发送记忆文本。"""
from functools import cached_property
from math import sqrt
from pathlib import Path
from uuid import uuid4
from zlib import crc32


def embed(texts: list[str]) -> list[list[float]]:
    result = []
    for text in texts:
        value = ''.join(text.casefold().split())
        vector = [0.] * 1024
        for width in (1, 2):
            for start in range(len(value) + 1 - width):
                vector[crc32(value[start:start + width].encode()) % len(vector)] += width
        length = sqrt(sum(v * v for v in vector)) or 1
        result.append([v / length for v in vector])
    return result


class Vectors:
    def __init__(self, path: Path | None, embed=embed):
        self.path = path
        self.embed = embed
        self.name = 'user_memories_v1' if path else 'memory_' + uuid4().hex

    @cached_property
    def client(self):
        import chromadb
        from chromadb.config import Settings
        options = Settings(anonymized_telemetry=False)
        if self.path is None:
            return chromadb.EphemeralClient(settings=options)
        return chromadb.PersistentClient(path=str(self.path), settings=options)

    @cached_property
    def collection(self):
        return self.client.get_or_create_collection(self.name, embedding_function=None)

    def replace(self, owner, key, version, text):
        if text is None:
            self.collection.delete(ids=[key])
            return
        self.collection.upsert(ids=[key], embeddings=self.embed([text]),
                               metadatas=[{'owner': owner, 'version': version}])

    def query(self, owner, text):
        matches = self.collection.query(query_embeddings=self.embed([text]), where={'owner': owner},
                                        n_results=5, include=['metadatas', 'distances'])
        return [(key, meta['version']) for key, meta, distance in zip(
            matches['ids'][0], matches['metadatas'][0], matches['distances'][0]) if distance < 1.9]
