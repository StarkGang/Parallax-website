"""Backfill the partial-refund state on legacy registrations.

Older rows used ``refund_status="completed"`` for both a full and a partial
refund, with ``payment_status="paid"`` marking the partial ones. ``completed``
now means fully refunded only, so those rows become ``partially_refunded``.

Dry run by default (read-only). Pass ``--apply`` to write. The update is
idempotent: after it runs, the rows no longer match the predicate.

Usage:
    .venv/Scripts/python.exe scripts/backfill_partial_refund_status.py
    .venv/Scripts/python.exe scripts/backfill_partial_refund_status.py --apply
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select, update

from app.db.session import get_session_factory
from app.models.registration import CollegeRegistration


async def main(apply: bool) -> int:
    async with get_session_factory()() as db:
        # Select only the columns we print: the local database may be behind a
        # migration that added unrelated columns to the model.
        rows = list(
            (
                await db.execute(
                    select(
                        CollegeRegistration.id,
                        CollegeRegistration.refund_id,
                        CollegeRegistration.refund_amount_paise,
                    ).where(
                        CollegeRegistration.refund_status == "completed",
                        CollegeRegistration.payment_status == "paid",
                    )
                )
            ).all()
        )
        print(f"matched={len(rows)}")
        for row in rows[:10]:
            print(
                f"  id={row.id} refund_id={row.refund_id} "
                f"refund_amount_paise={row.refund_amount_paise}"
            )
        if not apply:
            print("dry run: no rows changed (pass --apply to write)")
            return 0
        result = await db.execute(
            update(CollegeRegistration)
            .where(
                CollegeRegistration.refund_status == "completed",
                CollegeRegistration.payment_status == "paid",
            )
            .values(refund_status="partially_refunded")
        )
        await db.commit()
        print(f"updated={result.rowcount}")
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main("--apply" in sys.argv[1:])))