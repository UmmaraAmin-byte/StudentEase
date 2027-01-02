"""Pages, corrections, passages and search."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Text, cast, delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Category, Chunk, Material, Page, ReadMethod
from app.errors import NotFound
from app.ingestion import embeddings
from app.ingestion.chunking import split_page
from app.ingestion.pages import Block, parse_text
from app.services import sources


def index_pages(db: Session, material: Material, pages: Sequence[tuple[Page, list[Block]]]) -> None:
    """Build the searchable passages of these pages. Pages must be in order."""
    found = []
    for page, blocks in pages:
        passages, _ = split_page(blocks, page.heading_before)
        found += [(page, i, passage) for i, passage in enumerate(passages)]
    texts = [f"{p.heading}\n{p.text}" if p.heading else p.text for _, _, p in found]
    vectors = embeddings.embed(texts)
    db.add_all(
        Chunk(
            user_id=material.user_id,
            course_id=material.course_id,
            page_id=page.id,
            position=position,
            heading=passage.heading,
            text=passage.text,
            embedding=vector,
            embedding_model=embeddings.MODEL,
        )
        for (page, position, passage), vector in zip(found, vectors, strict=True)
    )


def get_page(db: Session, material: Material, number: int) -> Page:
    page = db.scalar(
        select(Page).where(
            Page.material_id == material.id,
            Page.user_id == material.user_id,
            Page.page_no == number,
        )
    )
    if page is None:
        raise NotFound("Page")
    return page


def to_review(db: Session, material: Material) -> list[int]:
    return list(
        db.scalars(
            select(Page.page_no)
            .where(
                Page.material_id == material.id, Page.user_id == material.user_id, Page.needs_review
            )
            .order_by(Page.page_no)
        )
    )


def review_page(db: Session, material: Material, page: Page, text: str | None) -> None:
    """The student confirms a page, or corrects it. A correction is searchable at once."""
    page.needs_review = False
    page.unsure = []
    page.note = None
    if text is not None and text != page.text:
        page.text, page.method, page.confidence = text, ReadMethod.corrected, None
        db.execute(delete(Chunk).where(Chunk.page_id == page.id, Chunk.user_id == page.user_id))
        index_pages(db, material, [(page, parse_text(text))])
        sources.forget(db, material.user_id, material.id, page.page_no)
    db.flush()


@dataclass
class Hit:
    chunk: Chunk
    page: Page
    material: Material


def rank(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, question: str, no_syllabus: bool = False
) -> list[uuid.UUID]:
    """Passage IDs, best first. Combines search by meaning with search by words.

    Every passage of the course is compared, which is exact. An approximate index is only
    worth its lost results when one course has hundreds of thousands of passages.
    """
    found = select(Chunk.id).where(Chunk.user_id == user_id, Chunk.course_id == course_id)
    if no_syllabus:
        found = (
            found.join(Page, Page.id == Chunk.page_id)
            .join(Material, Material.id == Page.material_id)
            .where(Material.category != Category.syllabus)
        )
    vector = embeddings.embed_question(question)
    distance = Chunk.embedding.cosine_distance(vector)
    by_meaning = db.scalars(found.order_by(distance).limit(30)).all()
    # Any of the words may match, and more matches rank higher.
    query = func.to_tsquery(
        "english",
        func.replace(cast(func.plainto_tsquery("english", question), Text), "&", "|"),
    )
    by_words = db.scalars(
        found.where(Chunk.words.op("@@")(query))
        # Many passages match the words equally well. Without the meaning their order is random.
        .order_by(func.ts_rank_cd(Chunk.words, query).desc(), distance)
        .limit(30)
    ).all()
    # Reciprocal rank fusion: a passage high in both lists comes first.
    scores: dict[uuid.UUID, float] = {}
    for ranking in (by_meaning, by_words):
        for place, chunk_id in enumerate(ranking):
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (60 + place)
    return sorted(scores, key=lambda c: scores[c], reverse=True)


def load(db: Session, user_id: uuid.UUID, chunk_ids: Sequence[uuid.UUID]) -> list[Hit]:
    """Passages with their page and document, in the given order."""
    rows = db.execute(
        select(Chunk, Page, Material)
        .join(Page, Page.id == Chunk.page_id)
        .join(Material, Material.id == Page.material_id)
        .where(Chunk.user_id == user_id, Chunk.id.in_(chunk_ids))
    )
    hits = {chunk.id: Hit(chunk, page, material) for chunk, page, material in rows}
    return [hits[c] for c in chunk_ids if c in hits]


def search(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, question: str, limit: int
) -> list[Hit]:
    return load(db, user_id, rank(db, user_id, course_id, question)[:limit])
