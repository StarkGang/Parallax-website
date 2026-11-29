"""Money rules: one source of truth, platform-fee exclusion, refund ledger.

These lock the admin money workflow: the charged total is the order amount
(platform fee included), the platform fee is kept on refunds, a refund is a
ledger row with a reason, and the detail payload exposes both the summary and
the full refund list.
"""

from __future__ import annotations

import base64

import pytest
from httpx import AsyncClient

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

pytestmark = pytest.mark.asyncio


async def _edition_id(client: AsyncClient) -> str:
    resp = await client.get("/api/v1/public/editions/current")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["id"]


async def _login(client: AsyncClient, email: str, role: str = "participant") -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "role": role, "fullName": "Money Tester"},
    )
    assert resp.status_code == 200, resp.text


async def _category(client: AsyncClient, edition_id: str) -> dict:
    resp = await client.get(f"/api/v1/editions/{edition_id}/registration")
    assert resp.status_code == 200, resp.text
    return next(item for item in resp.json()["data"]["categories"] if item["enabled"])


async def _profile(client: AsyncClient, edition_id: str, category_id: str, **overrides):
    body = {
        "categoryId": category_id,
        "fullName": "Meera Suresh",
        "email": "money-rules@example.test",
        "phone": "9876543210",
        "collegeName": "NSS College of Engineering",
        "course": "B.Tech",
        "branch": "Computer Science",
        "yearOfStudy": "3",
        "city": "Palakkad",
        "state": "Kerala",
        "gender": "female",
        "foodPreference": "veg",
        "needsAccommodation": False,
        **overrides,
    }
    return await client.put(
        f"/api/v1/editions/{edition_id}/registration/profile", json=body
    )


async def _pay(client: AsyncClient, edition_id: str, category: dict) -> str:
    for requirement in category["requiredDocuments"]:
        resp = await client.post(
            f"/api/v1/editions/{edition_id}/registration/documents/{requirement['type']}",
            files={"file": ("id.png", PNG, "image/png")},
        )
        assert resp.status_code == 200, resp.text
    submitted = await client.post(f"/api/v1/editions/{edition_id}/registration/submit")
    assert submitted.status_code == 200, submitted.text
    order_id = submitted.json()["data"]["payment"]["orderId"]
    paid = await client.post(
        f"/api/v1/editions/{edition_id}/registration/payments/{order_id}/mock"
    )
    assert paid.status_code == 200, paid.text
    return order_id


async def _detail(client: AsyncClient, edition_id: str, registration_id: str) -> dict:
    resp = await client.get(
        f"/api/v1/editions/{edition_id}/admin/registration/{registration_id}"
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_money_summary_comes_from_the_order(client: AsyncClient) -> None:
    await _login(client, "money-rules-a@example.test")
    edition_id = await _edition_id(client)
    category = await _category(client, edition_id)
    await _profile(client, edition_id, category["id"])
    order_id = await _pay(client, edition_id, category)

    # The registration id is on the profile payload.
    reg = (await client.get(f"/api/v1/editions/{edition_id}/registration")).json()["data"][
        "registration"
    ]
    await _login(client, "owner@parallax.local", "admin")
    detail = await _detail(client, edition_id, reg["id"])

    money = detail["money"]
    # Charged is the order amount (platform fee included), never recomputed.
    assert money["chargedPaise"] == detail["order"]["amountPaise"]
    assert money["platformFeePaise"] == detail["order"]["platformFeePaise"]
    assert money["passPaise"] + money["addonsPaise"] + money["stayPaise"] == (
        money["chargedPaise"] - money["platformFeePaise"]
    )
    assert money["refundablePaise"] == money["chargedPaise"] - money["platformFeePaise"]
    assert detail["refunds"] == []


async def test_refund_is_a_ledger_row_with_a_reason(client: AsyncClient) -> None:
    await _login(client, "money-rules-b@example.test")
    edition_id = await _edition_id(client)
    category = await _category(client, edition_id)
    await _profile(client, edition_id, category["id"], email="money-rules-b@example.test")
    await _pay(client, edition_id, category)
    reg = (await client.get(f"/api/v1/editions/{edition_id}/registration")).json()["data"][
        "registration"
    ]

    await _login(client, "owner@parallax.local", "admin")
    # A reason code and note are mandatory; the ledger is never blank.
    resp = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/{reg['id']}/refund",
        json={
            "action": "initiate",
            "amountPaise": 10000,
            "reasonCode": "customer_request",
            "note": "desk test",
        },
    )
    assert resp.status_code == 200, resp.text

    detail = await _detail(client, edition_id, reg["id"])
    assert len(detail["refunds"]) == 1
    row = detail["refunds"][0]
    assert row["amountPaise"] == 10000
    assert row["reasonCode"] == "customer_request"
    # A partial refund leaves money on the table and keeps the pass active.
    assert detail["money"]["refundablePaise"] == (
        detail["money"]["chargedPaise"]
        - detail["money"]["platformFeePaise"]
        - 10000
    )