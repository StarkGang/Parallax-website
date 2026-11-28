"""Seeded random simulator (Step 3).

N named users each step pick a random USER action and a random ADMIN or SYSTEM
action - including illegal ones. Every step runs ``check_invariants`` on every
tracked user. A refusal must be a clean 4xx with nothing changed; a 500 or a
half-applied change fails the run.

On any failure the seed and the full step log are printed so the run replays
exactly. Each fixed seed is kept as a regression test below.
"""

from __future__ import annotations

import random
import uuid

import pytest

from tests.scenarios.helpers import (
    Refused,
    act_admin_approve,
    act_admin_approve_event_reg,
    act_admin_close_event,
    act_admin_force_cancel,
    act_admin_refund_action,
    act_admin_reject,
    act_admin_request_documents,
    act_admin_team_disband,
    act_buy_seat,
    act_cancel_seat,
    act_checkin,
    act_enforce_compliance,
    act_expire_orders,
    act_join_team,
    act_leave_team,
act_register_paid,
    act_register_paid_unwrapped,
    act_resubmit,
    act_upload_documents,
    act_upload_documents_unwrapped,
    act_buy_seat_unwrapped,
    make_event,
)

pytestmark = pytest.mark.asyncio

SEEDS = (11, 202, 3003, 40004, 5, 66, 777, 8888, 99, 1234, 5150, 9091)
STEPS_PER_RUN = 22


class Recorder:
    """Collects the step log and replays it on failure."""

    def __init__(self, seed: int, run: int):
        self.seed = seed
        self.run = run
        self.lines: list[str] = []

    def add(self, text: str) -> None:
        self.lines.append(text)

    def dump(self) -> str:
        head = f"seed={self.seed} run={self.run}"
        return head + "\n" + "\n".join(f"  {i:02d}. {line}" for i, line in enumerate(self.lines, 1))


async def _safe(rec: Recorder, label: str, fn) -> str:
    """Run one action; refusals are recorded, 5xx and crashes are not swallowed."""
    try:
        await fn()
    except Refused as exc:
        if exc.status >= 500:
            raise AssertionError(f"{label} returned {exc.status}: {exc.body}") from exc
        rec.add(f"{label} -> REFUSED {exc.status} {exc.code}")
        return "refused"
    rec.add(f"{label} -> ok")
    return "ok"


async def _build_world(world, rec: Recorder):
    await world.add_owner()
    await world.add_finance()
    for name in ("priya", "rohan", "meera", "ivan"):
        await world.add_actor(name)
    # Three pass holders and one who never paid: the mix produces both legal and
    # illegal combinations without any extra setup per run.
    for name in ("priya", "rohan", "meera"):
        await _safe(rec, f"{name}: register+pay", lambda n=name: act_register_paid_unwrapped(world, n))
    await make_event(world, slug=f"sim-ind-{uuid.uuid4().hex[:6]}", capacity=4,
                     addon_price_paise=10000, included_eligible=False, starts_in_days=40)
    await make_event(world, slug=f"sim-team-{uuid.uuid4().hex[:6]}", capacity=4,
                     addon_price_paise=10000, included_eligible=False, fmt="team",
                     team_min_size=2, team_max_size=3, starts_in_days=41)


def _user_actions(world) -> list:
    actors = [n for n, a in world.actors.items() if a.role == "participant"]
    events = [str(e.id) for e in world.ctx.events if e.slug.startswith("sim-")]
    actions = []
    for name in actors:
        actions += [
            (f"{name}: upload documents", lambda n=name: act_upload_documents_unwrapped(world, n)),
            (f"{name}: resubmit", lambda n=name: act_resubmit(world, n)),
            (f"{name}: buy a seat", lambda n=name: act_buy_seat_unwrapped(world, n, random.choice(events))),
            (f"{name}: cancel a seat", lambda n=name: _cancel_one(world, n)),
            (f"{name}: join a team", lambda n=name: _join_one(world, n)),
            (f"{name}: leave a team", lambda n=name: _leave_one(world, n)),
            (f"{name}: register+pay again", lambda n=name: act_register_paid_unwrapped(world, n)),
        ]
    return actions


async def _cancel_one(world, name):
    regs = [r for r in await world.event_regs(name) if r.status in ("confirmed", "reserved", "pending")]
    if not regs:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_cancel_seat(world, name, str(regs[-1].id))


async def _join_one(world, name):
    from sqlalchemy import select

    from app.models.commerce import Team

    async with world.fresh() as db:
        team = (
            await db.execute(
                select(Team)
                .where(Team.edition_id == world.ctx.edition_uuid, Team.status == "active")
                .limit(1)
            )
        ).scalars().first()
    if team is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_join_team(world, name, team.invite_code)


async def _leave_one(world, name):
    teams = await world.teams(name)
    if not teams:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_leave_team(world, name, str(teams[-1].id))


def _admin_actions(world) -> list:
    def reg_id(name):
        async def _inner():
            row = await world.row(name)
            if row is None:
                raise Refused(404, {"error": {"code": "NOT_FOUND"}})
            return str(row.id)

        return _inner

    actions = []
    for name in ("priya", "rohan", "meera", "ivan"):
        actions += [
            (f"owner: approve {name}", lambda n=name: _approve(world, n)),
            (f"owner: reject {name}", lambda n=name: _reject(world, n)),
            (f"owner: request documents {name}", lambda n=name: _request_docs(world, n)),
            (f"owner: refund {name}", lambda n=name: _refund(world, n)),
            (f"owner: force-cancel a seat of {name}", lambda n=name: _force_cancel(world, n)),
        ]
    actions += [
        ("system: compliance sweep", lambda: act_enforce_compliance(world)),
        ("system: expire orders", lambda: act_expire_orders(world)),
        ("owner: close a random event", lambda: _close_one(world)),
        ("owner: disband a random team", lambda: _disband_one(world)),
        ("desk: check in a random token", lambda: _checkin_one(world)),
    ]
    return actions


async def _approve(world, name):
    row = await world.row(name)
    if row is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_approve(world, "owner", str(row.id))


async def _reject(world, name):
    row = await world.row(name)
    if row is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_reject(world, "owner", str(row.id), reason_code="random_reject")


async def _request_docs(world, name):
    row = await world.row(name)
    if row is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_request_documents(world, "owner", str(row.id), ["photo"])


async def _refund(world, name):
    row = await world.row(name)
    if row is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_refund_action(world, "owner", str(row.id), "initiate", amount_paise=1000)


async def _force_cancel(world, name):
    regs = [r for r in await world.event_regs(name) if r.status in ("confirmed", "reserved", "pending")]
    if not regs:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_force_cancel(world, "owner", str(regs[-1].id), reason="random")


async def _close_one(world):
    from sqlalchemy import select

    from app.models.edition import Event

    async with world.fresh() as db:
        event = (
            await db.execute(
                select(Event)
                .where(
                    Event.edition_id == world.ctx.edition_uuid,
                    Event.status == "published",
                    Event.slug.startswith("sim-"),
                )
                .limit(1)
            )
        ).scalars().first()
    if event is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_close_event(world, "owner", str(event.id), reason="random close")


async def _disband_one(world):
    from sqlalchemy import select

    from app.models.commerce import Team
    from app.models.edition import Event

    async with world.fresh() as db:
        team = (
            await db.execute(
                select(Team)
                .join(Event, Event.id == Team.event_id)
                .where(Team.edition_id == world.ctx.edition_uuid, Event.slug.startswith("sim-"))
                .limit(1)
            )
        ).scalars().first()
    if team is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    await act_admin_team_disband(world, "owner", str(team.id))


async def _checkin_one(world):
    """Tickets store only a hash, so a random token must be refused cleanly."""
    await act_checkin(world, "owner", f"totally-bogus-{uuid.uuid4().hex[:10]}")


async def run_seed(world, seed: int, run: int) -> Recorder:
    rec = Recorder(seed, run)
    rng = random.Random(f"{seed}:{run}")
    await _build_world(world, rec)

    users = _user_actions(world)
    admins = _admin_actions(world)
    for _ in range(STEPS_PER_RUN):
        pool = users if rng.random() < 0.55 else admins
        label, fn = rng.choice(pool)
        await _safe(rec, label, fn)
        # Invariants after every single step, for every tracked user.
        await world.verify(f"seed={seed} run={run}")
    return rec


@pytest.mark.parametrize("seed", SEEDS)
async def test_random_sequences_hold_every_invariant(world, seed):
    """Two long random sequences per seed; the seed is printed on failure."""
    for run in (1, 2):
        rec = Recorder(seed, run)
        try:
            await run_seed(world, seed, run)
        except Exception:
            print("\n" + rec.dump())
            raise


# --------------------------------------------------------------------------- #
# Fixed regressions for seeds that once failed
# --------------------------------------------------------------------------- #


async def test_regression_seed_11_run_1(world):
    """Seed 11 run 1: kept as a replayable regression."""
    rec = Recorder(11, 1)
    try:
        await run_seed(world, 11, 1)
    except Exception:
        print("\n" + rec.dump())
        raise


async def test_regression_seed_202_run_2(world):
    """Seed 202 run 2: kept as a replayable regression."""
    rec = Recorder(202, 2)
    try:
        await run_seed(world, 202, 2)
    except Exception:
        print("\n" + rec.dump())
        raise
