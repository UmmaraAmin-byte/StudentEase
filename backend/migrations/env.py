from alembic import context

from app.agents.runs import prepare_storage
from app.db.models import Base
from app.db.session import get_engine


def ours(_: object, name: str | None, kind: str, reflected: bool, compare_to: object) -> bool:
    """LangGraph has its own tables, with their own versions."""
    return not (kind == "table" and reflected and compare_to is None and name in LANGGRAPH)


LANGGRAPH = {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}

with get_engine().connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        include_object=ours,
    )
    with context.begin_transaction():
        context.run_migrations()
prepare_storage()
