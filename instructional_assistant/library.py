"""Document search over a folder the instructor chooses.

Everything in this module runs on the user's computer. Files are read, split
into passages, and stored in a small SQLite database in the user's profile.
Search combines keyword ranking (BM25) with optional semantic search from a
local embedding model (fastembed). If the embedding model is not installed or
not yet downloaded, keyword search still works.
"""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import threading
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx", ".pptx"}
CHUNK_CHARS = 900
CHUNK_OVERLAP = 150
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

# A passage must reach at least one of these to count as a match.
MIN_KEYWORD_COVERAGE = 0.5  # share of the question's content words found in the passage
MIN_SEMANTIC_SCORE = 0.62  # cosine similarity with the local embedding model

STOPWORDS = set(
    """a an and are as at be but by can could did do does for from had has have how i if in into is it its
    me my of on or our please should so tell than that the their them then there these they this to us
    was we what when where which who why will with would you your about explain describe mean means""".split()
)


# ============================================================
# Data types
# ============================================================


@dataclass
class Passage:
    doc_path: str
    doc_name: str
    page: int | None  # 1-based page or slide number, None for plain text
    text: str
    modified: str  # file modified date, YYYY-MM-DD
    title: str = ""
    score: float = 0.0

    def label(self) -> str:
        where = f", page {self.page}" if self.page else ""
        return f"{self.doc_name}{where}"


@dataclass
class IndexStatus:
    folder: str = ""
    documents: int = 0
    passages: int = 0
    semantic: bool = False
    skipped: list[str] = field(default_factory=list)
    message: str = ""


# ============================================================
# Text extraction
# ============================================================


def _clean(text: str) -> str:
    text = text.replace("­", "")  # soft hyphen
    text = re.sub(r"-\n(?=[a-z])", "", text)  # words broken across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _xml_text(xml: str, para_tag: str) -> str:
    xml = re.sub(rf"</{para_tag}>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        xml = xml.replace(a, b)
    return xml


def extract_pages(path: Path) -> tuple[list[tuple[int | None, str]], str]:
    """Return ([(page_number, text), ...], title) for one file."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        title = ""
        try:
            if reader.metadata and reader.metadata.title:
                title = str(reader.metadata.title).strip()
        except Exception:
            pass
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            try:
                pages.append((i, _clean(page.extract_text() or "")))
            except Exception:
                pages.append((i, ""))
        return pages, title
    if ext in (".txt", ".md"):
        return [(None, _clean(path.read_text(encoding="utf-8", errors="replace")))], ""
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        return [(None, _clean(_xml_text(xml, "w:p")))], ""
    if ext == ".pptx":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            names.sort(key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
            slides = []
            for n in names:
                num = int(re.search(r"slide(\d+)\.xml", n).group(1))
                slides.append((num, _clean(_xml_text(z.read(n).decode("utf-8", errors="replace"), "a:p"))))
        return slides, ""
    raise ValueError(f"Unsupported file type: {ext}")


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into passages of about `size` characters, breaking at paragraph or sentence ends."""
    text = text.strip()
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
            cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("\n"))
            if cut > size * 0.5:
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


# ============================================================
# Tokens and keyword ranking
# ============================================================

_TOKEN = re.compile(r"[a-z0-9]+(?:[._\-/][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df = Counter()
        for d in docs:
            df.update(set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.tf))
        if not self.tf:
            return out
        for i, tf in enumerate(self.tf):
            s = 0.0
            for t in query:
                f = tf.get(t)
                if f:
                    denom = f + self.k1 * (1 - self.b + self.b * self.len[i] / (self.avg or 1))
                    s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / denom
            out[i] = s
        return out


# ============================================================
# Local embeddings (optional)
# ============================================================


class Embedder:
    """Wraps fastembed. Stays unavailable, without raising, if the package or model is missing."""

    def __init__(self, cache_dir: Path, allow_download: bool = True):
        self.cache_dir = cache_dir
        self.allow_download = allow_download
        self._model = None
        self.error = ""

    def available(self) -> bool:
        if self._model is not None:
            return True
        try:
            from fastembed import TextEmbedding

            self.cache_dir.mkdir(parents=True, exist_ok=True)
            import os

            self._model = TextEmbedding(
                EMBED_MODEL,
                cache_dir=str(self.cache_dir),
                local_files_only=not self.allow_download,
                threads=max(1, (os.cpu_count() or 2) // 2),  # leave half the processor for questions
            )
            return True
        except Exception as e:  # not installed, offline before first download, etc.
            self.error = str(e)
            self._model = None
            return False

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.array(list(self._model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.maximum(norms, 1e-9)

    def embed_query(self, text: str) -> np.ndarray:
        if hasattr(self._model, "query_embed"):
            v = np.array(list(self._model.query_embed([text]))[0], dtype=np.float32)
        else:
            v = self.embed([text])[0]
        return v / max(float(np.linalg.norm(v)), 1e-9)


# ============================================================
# The index
# ============================================================


def index_path_for(folder: Path, data_dir: Path) -> Path:
    digest = hashlib.sha1(str(folder.resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return data_dir / "index" / f"{digest}.sqlite"


class DocumentLibrary:
    def __init__(self, folder: str | Path, data_dir: Path, embedder: Embedder | None = None):
        self.folder = Path(folder)
        self.db_path = index_path_for(self.folder, data_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self._lock = threading.Lock()
        self._passages: list[Passage] = []
        self._bm25: BM25 | None = None
        self._vectors: np.ndarray | None = None
        self.status = IndexStatus(folder=str(self.folder))
        # Indexing steps aside while this is set (a question is being answered) and stops when cancelled.
        self.questions_waiting = threading.Event()
        self.cancelled = threading.Event()
        self._init_db()

    # ---------- storage ----------

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS docs (
                    path TEXT PRIMARY KEY, name TEXT, mtime REAL, size INTEGER,
                    title TEXT, indexed_at TEXT);
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY, path TEXT, page INTEGER, text TEXT, vector BLOB);
                CREATE INDEX IF NOT EXISTS chunks_path ON chunks(path);
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
                """
            )

    # ---------- indexing ----------

    def files(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        return sorted(
            p
            for p in self.folder.rglob("*")
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith("~$")
        )

    EMBED_BATCH = 64
    PARTIAL_LOAD_SECONDS = 30

    def _wait_for_questions(self):
        """Pause between small steps while a question is being answered."""
        while self.questions_waiting.is_set() and not self.cancelled.is_set():
            time.sleep(0.1)

    def refresh(
        self,
        progress: Callable[[str], None] | None = None,
        on_partial: Callable[["DocumentLibrary"], None] | None = None,
    ) -> IndexStatus:
        """Index new and changed files, drop deleted ones, then load the index into memory.

        Each file is saved as soon as it is read, so an interrupted run keeps its work. Every
        PARTIAL_LOAD_SECONDS the documents read so far are loaded and passed to on_partial, so
        questions can use them before the whole folder is done.
        """
        say = progress or (lambda _m: None)
        if not self.folder.is_dir():
            self.status = IndexStatus(folder=str(self.folder), message="Folder not found.")
            return self.status

        use_vectors = bool(self.embedder and self.embedder.available())
        skipped: list[str] = []
        last_partial = time.time()
        with self._lock, self._connect() as db:
            row = db.execute("SELECT value FROM meta WHERE key='embed_model'").fetchone()
            stored_model = row[0] if row else ""
            missing_vectors = db.execute("SELECT 1 FROM chunks WHERE vector IS NULL LIMIT 1").fetchone()
            if use_vectors and (stored_model != EMBED_MODEL or missing_vectors):
                # Vectors missing or made by another model: rebuild everything once.
                db.execute("DELETE FROM docs")
                db.execute("DELETE FROM chunks")
            db.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES('embed_model', ?)",
                (EMBED_MODEL if use_vectors else "",),
            )

            known = {row[0]: (row[1], row[2]) for row in db.execute("SELECT path, mtime, size FROM docs")}
            present = self.files()
            present_keys = {str(p) for p in present}

            for gone in set(known) - present_keys:
                db.execute("DELETE FROM docs WHERE path=?", (gone,))
                db.execute("DELETE FROM chunks WHERE path=?", (gone,))

            changed = []
            for p in present:
                st = p.stat()
                if known.get(str(p)) != (st.st_mtime, st.st_size):
                    changed.append(p)

            db.commit()
            total = len(changed)
            for n, p in enumerate(changed, start=1):
                if self.cancelled.is_set():
                    break
                self._wait_for_questions()
                say(f"Indexing {n} of {total}: reading {p.name}")
                try:
                    pages, title = extract_pages(p)
                except Exception as e:
                    skipped.append(f"{p.name}: {e}")
                    continue
                rows = [(pg, c) for pg, text in pages for c in chunk_text(text)]
                if not rows:
                    skipped.append(f"{p.name}: no readable text (a scanned PDF needs OCR first)")
                vectors: list[bytes | None] = [None] * len(rows)
                if use_vectors and rows:
                    texts = [c for _, c in rows]
                    vectors = []
                    for start in range(0, len(texts), self.EMBED_BATCH):
                        if self.cancelled.is_set():
                            break
                        self._wait_for_questions()
                        pct = int(100 * start / len(texts))
                        say(f"Indexing {n} of {total}: {p.name} ({pct}%)")
                        vectors.extend(v.tobytes() for v in self.embedder.embed(texts[start : start + self.EMBED_BATCH]))
                    if self.cancelled.is_set():
                        break
                st = p.stat()
                db.execute("DELETE FROM chunks WHERE path=?", (str(p),))
                db.executemany(
                    "INSERT INTO chunks(path, page, text, vector) VALUES(?,?,?,?)",
                    [(str(p), pg, c, v) for (pg, c), v in zip(rows, vectors)],
                )
                db.execute(
                    "INSERT OR REPLACE INTO docs(path, name, mtime, size, title, indexed_at) VALUES(?,?,?,?,?,?)",
                    (str(p), p.name, st.st_mtime, st.st_size, title, datetime.now().isoformat(timespec="seconds")),
                )
                db.commit()
                if on_partial and n < total and time.time() - last_partial >= self.PARTIAL_LOAD_SECONDS:
                    self._load(use_vectors)
                    on_partial(self)
                    last_partial = time.time()
            db.commit()
        self._load(use_vectors)
        self.status.skipped = skipped
        self.status.message = (
            f"{self.status.documents} documents, {self.status.passages} passages"
            + ("" if self.status.semantic else " (keyword search only)")
        )
        return self.status

    def _load(self, use_vectors: bool):
        with self._connect() as db:
            docs = {
                r[0]: (r[1], r[2], r[3] or "")
                for r in db.execute("SELECT path, name, mtime, title FROM docs")
            }
            rows = db.execute("SELECT path, page, text, vector FROM chunks ORDER BY path, id").fetchall()
        passages, vecs = [], []
        for path, page, text, vector in rows:
            name, mtime, title = docs.get(path, (Path(path).name, 0, ""))
            modified = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d") if mtime else ""
            passages.append(Passage(path, name, page, text, modified, title))
            vecs.append(vector)
        self._passages = passages
        self._bm25 = BM25([tokenize(p.text + " " + p.doc_name) for p in passages])
        semantic = use_vectors and passages and all(v is not None for v in vecs)
        self._vectors = (
            np.vstack([np.frombuffer(v, dtype=np.float32) for v in vecs]) if semantic else None
        )
        self.status = IndexStatus(
            folder=str(self.folder),
            documents=len(docs),
            passages=len(passages),
            semantic=bool(semantic),
        )

    def documents(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT path, name, mtime, title FROM docs ORDER BY name").fetchall()
        return [
            {
                "path": r[0],
                "name": r[1],
                "modified": datetime.fromtimestamp(r[2]).strftime("%Y-%m-%d"),
                "title": r[3] or "",
            }
            for r in rows
        ]

    # ---------- search ----------

    def search(self, question: str, k: int = 4) -> list[Passage]:
        """Return up to k passages that support an answer, or [] if nothing fits."""
        if not self._passages:
            return []
        q_tokens = tokenize(question)
        kw = self._bm25.scores(q_tokens) if q_tokens else np.zeros(len(self._passages))
        q_set = set(q_tokens)
        coverage = np.array(
            [
                len(q_set & set(tokenize(p.text + " " + p.doc_name))) / len(q_set) if q_set else 0.0
                for p in self._passages
            ]
        )

        sem = None
        if self._vectors is not None and self.embedder is not None:
            try:
                sem = self._vectors @ self.embedder.embed_query(question)
            except Exception:
                sem = None

        # Reciprocal rank fusion of the two rankings.
        fused = np.zeros(len(self._passages))
        for ranking in (kw, sem):
            if ranking is None:
                continue
            order = np.argsort(-ranking)
            for rank, idx in enumerate(order[:50]):
                fused[idx] += 1.0 / (60 + rank)

        results = []
        for idx in np.argsort(-fused):
            if fused[idx] <= 0 or len(results) >= k:
                break
            relevant = (kw[idx] > 0 and coverage[idx] >= MIN_KEYWORD_COVERAGE) or (
                sem is not None and sem[idx] >= MIN_SEMANTIC_SCORE
            )
            if not relevant:
                continue
            p = self._passages[idx]
            results.append(
                Passage(p.doc_path, p.doc_name, p.page, p.text, p.modified, p.title, float(fused[idx]))
            )
        return results


def describe_sources(passages: Iterable[Passage]) -> list[dict]:
    """Source list for the window: one entry per document page, in ranked order."""
    by_key: dict = {}
    out = []
    for n, p in enumerate(passages, start=1):
        key = (p.doc_path, p.page)
        if key in by_key:
            by_key[key]["numbers"].append(n)
            continue
        entry = {
            "numbers": [n],
            "label": p.label(),
            "path": p.doc_path,
            "page": p.page,
            "modified": p.modified,
            "title": p.title,
        }
        by_key[key] = entry
        out.append(entry)
    return out
