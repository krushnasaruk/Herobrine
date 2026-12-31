"""Re-embed stored records with the configured model, or switch back to an earlier one.

Usage: python -m app.historical.reindex [--target all|historical|complaints]
       python -m app.historical.reindex --restore MODEL [--target ...]

Vectors are staged first and switched in at the end, so stopping this command is safe: run it
again and it continues with the records that are still missing.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Literal

from app.api.container import build_default_container
from app.core.config import get_settings
from app.core.errors import AppError
from app.interfaces.historical import EmbeddingTarget
from app.schemas.historical import EmbeddingRebuildRequest

_ACTOR = "operator:reindex_command"


async def run(target: Literal["all", "historical", "complaints"], restore: str | None) -> str:
    """Execute one re-index or restore against the configured database."""
    container = build_default_container(get_settings())
    if container.database_manager is None:
        raise SystemExit("Re-indexing needs PostgreSQL; the memory store has nothing to keep.")
    container.database_manager.initialize()
    service = container.historical_import_service
    try:
        if restore:
            kinds: list[EmbeddingTarget] = []
            if target in {"all", "historical"}:
                kinds.append("historical")
            if target in {"all", "complaints"}:
                kinds.append("complaint")
            counts = [
                f"{kind}={await service.restore_embeddings(kind, restore, actor_id=_ACTOR)}"
                for kind in kinds
            ]
            return f"restored {restore}: {', '.join(counts)}"
        done = await service.rebuild_embeddings(
            EmbeddingRebuildRequest(target=target), actor_id=_ACTOR
        )
        return (
            f"model={done.model} historical={done.historical_processed} "
            f"complaints={done.complaints_processed} rebuilt={done.rebuilt_count} "
            f"unchanged={done.reused_count}"
        )
    finally:
        await container.aclose()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("all", "historical", "complaints"), default="all")
    parser.add_argument("--restore", metavar="MODEL")
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(asyncio.run(run(args.target, args.restore)) + "\n")
    except AppError as exc:
        sys.stderr.write(f"{exc.code}: {exc.message}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
