import gc
import os
import re
import uuid
import threading


class RAGSystem:
    def __init__(self, db_path="chroma_db", collection_name="knowledge_base"):
        # Heavy deps stay lazy: importing rag.py must not pull torch/chroma
        # until a RAG system is actually created.
        global chromadb, SentenceTransformer
        import chromadb
        from sentence_transformers import SentenceTransformer

        # Rebuild and search must not run on the same collection concurrently.
        self._lock = threading.RLock()
        self.client = chromadb.PersistentClient(path=db_path)
        self.collection_name = collection_name
        self.collection = self.client.get_or_create_collection(name=collection_name)
        # Легкая модель для эмбеддингов (поддерживает русский)
        self.embedder = SentenceTransformer('intfloat/multilingual-e5-small')

    def close(self):
        """Освобождает файловые локи ChromaDB и память эмбеддера."""
        with self._lock:
            collection = self.collection
            client = self.client
            self.collection = None
            self.client = None
            if collection is not None:
                del collection
            if client is not None:
                closer = getattr(client, "close", None)
                stopped = False
                if callable(closer):
                    try:
                        closer()
                        stopped = True
                    except Exception:
                        pass
                if not stopped:
                    system = getattr(client, "_system", None)
                    stop = getattr(system, "stop", None)
                    if callable(stop):
                        try:
                            stop()
                            stopped = True
                        except Exception:
                            pass
                if not stopped:
                    try:
                        from chromadb.api.client import SharedSystemClient

                        SharedSystemClient.clear_system_cache()
                    except Exception:
                        pass
                del client
            self.embedder = None
            gc.collect()

    def _require_collection(self):
        collection = self.collection
        if collection is None:
            raise RuntimeError("RAG: коллекция закрыта (close())")
        return collection

    def _split_text(self, text, size=900, overlap=150):
        """Режет документ на куски по границам предложений/строк."""
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return []
        if len(text) <= size:
            return [text]

        chunks = []
        start = 0
        while start < len(text):
            end = min(len(text), start + size)
            if end < len(text):
                window = text[start:end]
                cut = max(
                    window.rfind(". "),
                    window.rfind("! "),
                    window.rfind("? "),
                    window.rfind(" "),
                )
                if cut > size // 2:
                    end = start + cut + 1

            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)

            if end >= len(text):
                break
            start = max(end - overlap, start + 1)

        return chunks

    def update_base(self, docs_dir):
        """Пересборка под общим замком: поиск не увидит полуготовую базу."""
        with self._lock:
            return self._update_base(docs_dir)

    def _update_base(self, docs_dir):
        """Рекурсивно перечитывает папку и атомарно подменяет коллекцию."""
        self._require_collection()
        global pymupdf
        import pymupdf  # для PDF

        texts = []
        ids = []
        metadatas = []

        candidates = []
        for root_dir, dirnames, filenames in os.walk(docs_dir):
            dirnames[:] = sorted(
                d for d in dirnames if not d.startswith(".") and d != "__pycache__"
            )
            for filename in sorted(filenames):
                low = filename.lower()
                if low.startswith(".") or low.endswith((".bak", ".tmp")):
                    continue
                if not low.endswith((".txt", ".md", ".pdf")):
                    continue
                filepath = os.path.join(root_dir, filename)
                rel = os.path.relpath(filepath, docs_dir).replace(os.sep, "/")
                candidates.append((rel, filepath))
        for rel, filepath in sorted(candidates, key=lambda item: item[0]):
            try:
                if rel.lower().endswith((".txt", ".md")):
                    with open(
                        filepath, "r", encoding="utf-8", errors="replace"
                    ) as f:
                        raw = f.read()
                elif rel.lower().endswith(".pdf"):
                    doc = pymupdf.open(filepath)
                    try:
                        raw = chr(12).join(page.get_text() for page in doc)
                    finally:
                        doc.close()
                else:
                    continue
            except Exception as exc:
                print(f"RAG: пропущен файл {rel}: {exc}")
                continue

            for index, chunk in enumerate(self._split_text(raw)):
                texts.append("passage: " + chunk)
                ids.append(f"{rel}::{index}")
                metadatas.append({"source": rel, "chunk": index})

        # Nothing to index: keep the old collection intact.
        if not texts:
            return 0

        # Build a separate collection first. The live collection is never
        # touched until the new one is complete and verified.
        temp_name = f"{self.collection_name}__tmp_{uuid.uuid4().hex[:10]}"
        temp = self.client.create_collection(name=temp_name)
        old_collection = self.collection
        old_name = self.collection_name

        try:
            for start in range(0, len(texts), 32):
                batch_texts = texts[start:start + 32]
                batch_ids = ids[start:start + 32]
                batch_metadatas = metadatas[start:start + 32]
                embeddings = self.embedder.encode(
                    batch_texts, batch_size=16, show_progress_bar=False
                ).tolist()
                temp.upsert(
                    embeddings=embeddings,
                    documents=batch_texts,
                    metadatas=batch_metadatas,
                    ids=batch_ids,
                )
            if temp.count() != len(texts):
                raise RuntimeError(
                    f"RAG: новая коллекция неполная "
                    f"({temp.count()} из {len(texts)})"
                )

            # Rename old -> backup, temp -> live name, then drop backup.
            backup_name = f"{old_name}__old_{uuid.uuid4().hex[:8]}"
            old_collection.modify(name=backup_name)
            try:
                temp.modify(name=old_name)
            except Exception:
                old_collection.modify(name=old_name)
                raise
            self.collection = temp
            self.collection_name = old_name
            try:
                self.client.delete_collection(backup_name)
            except Exception:
                pass
        except Exception:
            try:
                self.client.delete_collection(temp_name)
            except Exception:
                pass
            raise

        return len(texts)

    def search_detailed(self, query, k=2):
        """Возвращает список {'text', 'source'}."""
        with self._lock:
            return self._search_detailed(query, k)

    def _search_detailed(self, query, k=2):
        try:
            collection = self._require_collection()
            total = collection.count()
        except Exception:
            return []
        if total == 0:
            return []

        k = max(1, min(int(k), total))
        query_embed = self.embedder.encode(
            ["query: " + query], show_progress_bar=False
        ).tolist()
        try:
            results = collection.query(
                query_embeddings=query_embed,
                n_results=k,
                include=["documents", "metadatas"],
            )
        except Exception:
            return []

        found = []
        documents = (results.get("documents") or [[]])[0] or []
        metadatas = (results.get("metadatas") or [[]])[0] or []
        for index, document in enumerate(documents):
            if not document:
                continue
            metadata = metadatas[index] if index < len(metadatas) else {}
            found.append(
                {
                    "text": document,
                    "source": (metadata or {}).get("source", "?"),
                }
            )
        return found

    def search(self, query, k=2):
        """Совместимый текстовый поиск."""
        found = self.search_detailed(query, k=k)
        if not found:
            return ""
        return "\n\n".join(item["text"] for item in found)

    def count(self):
        """Сколько кусков лежит в этой коллекции"""
        with self._lock:
            try:
                return self._require_collection().count()
            except Exception:
                return 0
