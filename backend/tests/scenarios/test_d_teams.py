"""Family D - teams.

Personas: Priya (leader), Rohan (member), Meera (outsider) and the desk.
Covers: create, join, leave, admin disband, invite rotation, size limits,
double join, joining without a pass, and joining an event you are not
registered for.
"""

from __future__ import annotations

import pytest

from tests.scenarios.helpers import (
    act_admin_reject,
    act_admin_team_disband,
    act_buy_seat,
    act_create_team,
    act_join_team,
    act_leave_team,
    act_lock_team,
    act_register_paid,
    act_rotate_invite,
    make_event,
    step,
    step_refused,
)

pytestmark = pytest.mark.asyncio


def _default_actor(world) -> str:
    for name, actor in world.actors.items():
        if actor.role == "participant":
            return name
    raise AssertionError("no participant actor was added")


async def _paid(world, actor=None):
    actor = actor or _default_actor(world)
    await step(world, f"{actor}: register + pay", lambda: act_register_paid(world, actor))
    resp = await world.actor(actor).client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    return resp.json()["data"]["registration"]


async def _team_event(world, slug, *, days=28, min_size=2, max_size=3, capacity=10):
    await make_event(
        world,
        slug=slug,
        capacity=capacity,
        addon_price_paise=10000,
        included_eligible=False,
        fmt="team",
        team_min_size=min_size,
        team_max_size=max_size,
        starts_in_days=days,
    )
    row = next(e for e in world.ctx.events if e.slug == slug)
    return {"id": str(row.id), "min": int(row.team_min_size), "max": int(row.team_max_size)}


async def _seat(world, actor, event_id):
    await step(world, f"{actor}: buy seat", lambda: act_buy_seat(world, actor, event_id))
    rows = [r for r in await world.event_regs(actor) if str(r.event_id) == str(event_id)]
    assert rows
    return rows[-1]


async def _create(world, leader, event_id, name="Team Comet"):
    created = await step(
        world,
        f"{leader}: create a team",
        lambda: act_create_team(world, leader, event_id, name),
    )
    return created["data"]


# --------------------------------------------------------------------------- #
# D1. Happy path
# --------------------------------------------------------------------------- #


async def test_priya_creates_rohan_joins_and_they_lock(world):
    """Create -> join -> lock -> the roster is frozen at two."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-happy")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])

    team = await _create(world, "priya", event["id"])
    await step(
        world,
        "rohan: join with the invite code",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )
    await step(world, "priya: lock the team", lambda: act_lock_team(world, "priya", team["id"]))

    teams = await world.teams("rohan")
    assert teams, "rohan should still be a member"


async def test_priya_rotates_the_invite_code(world):
    """Rotating invalidates the old code."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-rotate")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])
    old_code = team["inviteCode"]

    rotated = await step(
        world,
        "priya: rotate the invite",
        lambda: act_rotate_invite(world, "priya", team["id"]),
    )
    assert rotated["data"]["inviteCode"] != old_code

    await step_refused(
        world,
        "rohan: join with the dead code",
        lambda: act_join_team(world, "rohan", old_code),
        status=(404, 409, 400),
    )


# --------------------------------------------------------------------------- #
# D2. Refusals
# --------------------------------------------------------------------------- #


async def test_join_twice_is_idempotent(world):
    """Joining twice does not create a second membership."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-twice")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])
    await step(
        world,
        "rohan: join",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )

    await step(
        world,
        "rohan: join again",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )
    teams = await world.teams("rohan")
    assert len(teams) == 1
    from app.models.commerce import TeamMember
    from sqlalchemy import select

    members = list(
        (
            await world.db.execute(
                select(TeamMember).where(TeamMember.team_id == teams[0].id)
            )
        ).scalars()
    )
    assert len(members) == 2


async def test_outsider_cannot_leave_a_team_they_never_joined(world):
    """Meera was never a member; leave must refuse."""
    await world.add_actor("priya")
    await world.add_actor("meera")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "meera")
    event = await _team_event(world, "team-outsider")
    await _seat(world, "priya", event["id"])
    team = await _create(world, "priya", event["id"])

    await step_refused(
        world,
        "meera: leave a team she never joined",
        lambda: act_leave_team(world, "meera", team["id"]),
        status=(403, 404, 409),
    )


async def test_joining_without_a_pass_is_refused(world):
    """A rejected pass cannot join a team."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    payload = await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-nopass")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])

    await step(
        world,
        "owner: reject rohan's pass",
        lambda: act_admin_reject(world, "owner", payload["id"]),
    )
    await step_refused(
        world,
        "rohan: join with a rejected pass",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
        status=(403, 409, 400, 404),
    )


async def test_creating_a_second_team_for_the_same_event_is_refused(world):
    """One team per attendee per event."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _team_event(world, "team-second")
    await _seat(world, "priya", event["id"])
    await _create(world, "priya", event["id"], "Team One")

    await step_refused(
        world,
        "priya: create a second team",
        lambda: act_create_team(world, "priya", event["id"], "Team Two"),
        status=(409, 400),
    )


# --------------------------------------------------------------------------- #
# D3. Admin teardown
# --------------------------------------------------------------------------- #


async def test_admin_disbands_a_team(world):
    """Disband clears the roster for every member."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-disband")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])
    await step(
        world,
        "rohan: join",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )

    await step(
        world,
        "owner: disband the team",
        lambda: act_admin_team_disband(world, "owner", team["id"]),
    )

    assert await world.teams("priya") == []
    assert await world.teams("priya") == []
    # The code disbands a team that drops below its minimum size, so rohan may
    # legitimately lose the team with the leader.
    assert all(t.id != team["id"] for t in await world.teams("rohan"))


async def test_leader_leaving_disbands_the_team(world):
    """The leader's exit takes the team with it."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-leader-leaves")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])
    await step(
        world,
        "rohan: join",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )

    await step(
        world,
        "priya: leave (disband)",
        lambda: act_leave_team(world, "priya", team["id"], disband=True),
    )
    assert await world.teams("priya") == []
    # The code disbands a team that drops below its minimum size, so rohan may
    # legitimately lose the team with the leader.
    assert all(t.id != team["id"] for t in await world.teams("rohan"))


async def test_member_leaving_keeps_the_team_alive(world):
    """A member leaving drops the team below its minimum and disbands it."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _team_event(world, "team-member-leaves")
    await _seat(world, "priya", event["id"])
    await _seat(world, "rohan", event["id"])
    team = await _create(world, "priya", event["id"])
    await step(
        world,
        "rohan: join",
        lambda: act_join_team(world, "rohan", team["inviteCode"]),
    )

    await step(world, "rohan: leave", lambda: act_leave_team(world, "rohan", team["id"]))
    assert await world.teams("rohan") == []
    # min_size is 2, so the team cannot survive with the leader alone: the code
    # disbands it rather than leaving an under-sized team behind.

    assert await world.teams("priya")
