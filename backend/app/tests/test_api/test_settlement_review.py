"""HTTP-level synthetic tests for the explicit-input, no-provider settlement route."""
import hashlib

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.main import app

PATH = "/api/v1/analytics/settlement-review"
PAY = b"payment_id,amount,currency,captured_at\nEXAMPLE-PAYMENT-ID,0.3,INR,2025-01-02T00:00:00Z\n"
PAYOUT = (b"payout_id,payment_id,amount,currency,settled_at\n"
          b"EXAMPLE-A,EXAMPLE-PAYMENT-ID,0.1,INR,2025-01-03T00:00:00Z\n"
          b"EXAMPLE-B,EXAMPLE-PAYMENT-ID,0.2,INR,2025-01-04T00:00:00Z\n")
FIELDS = dict(window_start="2025-01-01T00:00:00Z",window_end="2025-02-01T00:00:00Z",
              observed_through="2025-02-10T00:00:00Z",confirm_selected_feeds="true",
              assert_complete_observation="false")


def files(pay=PAY, payout=PAYOUT):
    return {"payments": ("payment.csv", pay, "text/csv"), "payouts": ("payout.csv", payout, "text/csv")}


@pytest.mark.asyncio
async def test_exact_selected_feeds_and_receipt(client):
    response = await client.post(PATH, files=files(), data=FIELDS)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.json()
    assert not payload["certified"]
    assert payload["cases"][0]["classification"] == "observed_split_exact"
    assert payload["cases"][0]["observed_payout_amount"] == "0.3"
    assert payload["cases"][0]["observed_delta"] == "0.0"
    assert payload["source_evidence"]["payments"] == {"sha256": hashlib.sha256(PAY).hexdigest(), "bytes": len(PAY)}
    assert payload["source_evidence"]["payouts"] == {"sha256": hashlib.sha256(PAYOUT).hexdigest(), "bytes": len(PAYOUT)}
    assert "EXAMPLE-PAYMENT-ID" not in response.text and "EXAMPLE-A" not in response.text


@pytest.mark.asyncio
async def test_no_auth_denied(monkeypatch):
    monkeypatch.setenv("AUTH_BYPASS", "false")
    get_settings.cache_clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as client:
            response = await client.post(PATH, files=files(), data=FIELDS)
        assert response.status_code == 401, response.text
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("pay", [b"bad,headers\nPRIVATE-MARKER", PAY+b"bad,extra,fields\n", PAY.replace(b"0.3",b"0.0000001"), PAY.replace(b"0.3",b"NaN"), PAY.replace(b"0.3", b"\xff"), PAY+b'"unterminated,1,INR,2025-01-01T00:00:00Z'])
async def test_invalid_csv_refusal_does_not_echo_rows(client,pay):
    response = await client.post(PATH, files=files(pay), data=FIELDS)
    assert response.status_code == 422, response.text
    assert "EXAMPLE-PAYMENT-ID" not in response.text and "PRIVATE-MARKER" not in response.text


@pytest.mark.asyncio
async def test_combined_cap_and_empty_is_observation(client):
    pay_header = PAY.splitlines()[0]+b"\n"
    pay = pay_header+b"".join(f"P{i},1,INR,2025-01-02T00:00:00Z\n".encode() for i in range(500))
    payout_header = PAYOUT.splitlines()[0]+b"\n"
    ok = await client.post(PATH,files=files(pay,payout_header),data=FIELDS)
    assert ok.status_code == 200 and ok.json()["coverage"]["payment_rows"]==500
    excess = await client.post(PATH,files=files(pay,PAYOUT),data=FIELDS)
    assert excess.status_code==422 and "500" in excess.text
    empty = await client.post(PATH,files=files(pay_header,payout_header),data=FIELDS)
    assert empty.status_code==200 and empty.json()["status"]=="no_observed_rows" and not empty.json()["certified"]


@pytest.mark.asyncio
async def test_size_and_scope_fail_closed(client):
    big = await client.post(PATH,files=files(b"x"*1048577),data=FIELDS)
    assert big.status_code==413
    for invalid in [FIELDS|{"window_end":"PRIVATE-MARKER"},FIELDS|{"confirm_selected_feeds":"false"},FIELDS|{"assert_complete_observation":"yes"},FIELDS|{"extra":"PRIVATE-MARKER"}]:
        res = await client.post(PATH,files=files(),data=invalid)
        assert res.status_code==422 and "PRIVATE-MARKER" not in res.text
