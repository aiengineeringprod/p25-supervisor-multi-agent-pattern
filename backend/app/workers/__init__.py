"""Worker registry. One module per worker agent; the supervisor only sees names and the specs below."""

from .analyst import SPEC as ANALYST
from .base import WorkerContext, WorkerOutput, WorkerSpec
from .dispatcher import SPEC as DISPATCHER
from .researcher import SPEC as RESEARCHER
from .writer import SPEC as WRITER

WORKERS: dict[str, WorkerSpec] = {spec.name: spec for spec in (RESEARCHER, ANALYST, WRITER, DISPATCHER)}

__all__ = ["WORKERS", "WorkerContext", "WorkerOutput", "WorkerSpec"]
