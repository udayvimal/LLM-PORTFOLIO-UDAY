"""Knowledge base search used by Agent Assist and for policy questions."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import make_union

KB_DIR = Path(__file__).resolve().parent.parent / "data" / "kb"


@dataclass
class Article:
    id: str
    title: str
    body: str


class KnowledgeBase:
    def __init__(self, folder: Path = KB_DIR):
        self.articles: list[Article] = []
        for path in sorted(folder.glob("*.md")):
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            title = lines[0].lstrip("# ").strip()
            self.articles.append(Article(path.stem, title, "\n".join(lines[1:]).strip()))
        self.vectorizer = make_union(
            TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english"),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
        )
        # Titles say what an article is for, so they count three times as much as body text.
        self.matrix = self.vectorizer.fit_transform([(a.title + " ") * 3 + a.body for a in self.articles])

    def search(self, query: str, k: int = 2, min_score: float = 0.08) -> list[tuple[Article, float]]:
        scores = cosine_similarity(self.vectorizer.transform([query]), self.matrix)[0]
        ranked = sorted(zip(self.articles, scores), key=lambda x: x[1], reverse=True)
        return [(a, round(float(s), 3)) for a, s in ranked[:k] if s >= min_score]
