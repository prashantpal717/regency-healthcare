from __future__ import annotations

import pytest
import httpx


async def test_list_doctors(client: httpx.AsyncClient, doctor) -> None:
    r = await client.get("/api/doctors")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    # Verify schema shape
    doc = body[0]
    assert "id" in doc
    assert "full_name" in doc
    assert "specialty_name_en" in doc
    assert "hospital_name_en" in doc
    assert "rating" in doc


async def test_list_doctors_filter_by_specialty(
    client: httpx.AsyncClient, doctor, specialty
) -> None:
    r = await client.get(f"/api/doctors?specialty={specialty.slug}")
    assert r.status_code == 200
    body = r.json()
    assert all(d["specialty_slug"] == specialty.slug for d in body)


async def test_list_doctors_filter_by_city(
    client: httpx.AsyncClient, doctor, hospital
) -> None:
    r = await client.get(f"/api/doctors?city={hospital.city}")
    assert r.status_code == 200
    body = r.json()
    assert len(body) >= 1
    assert all(d["hospital_city"] == hospital.city for d in body)


async def test_get_doctor_by_id(client: httpx.AsyncClient, doctor) -> None:
    r = await client.get(f"/api/doctors/{doctor.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == str(doctor.id)
    assert body["full_name"] == doctor.full_name
    assert body["qualification"] == doctor.qualification


async def test_get_doctor_not_found(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/doctors/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


async def test_get_doctor_availability(
    client: httpx.AsyncClient, doctor, slot
) -> None:
    r = await client.get(f"/api/doctors/{doctor.id}/availability")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    # slot fixture creates a slot for tomorrow
    assert len(body) >= 1
    s = body[0]
    assert "id" in s
    assert "start_time" in s
    assert s["is_booked"] is False


async def test_get_slots_for_date(
    client: httpx.AsyncClient, doctor, slot
) -> None:
    import datetime as dt
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    r = await client.get(f"/api/doctors/{doctor.id}/slots?date={tomorrow}")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1


async def test_search_doctors_fallback(client: httpx.AsyncClient) -> None:
    # Meilisearch is not running in tests — should return empty list gracefully
    r = await client.get("/api/doctors/search?q=cardiology")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
