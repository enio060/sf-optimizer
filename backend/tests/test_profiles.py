from __future__ import annotations

from fastapi.testclient import TestClient


def test_list_and_create_profiles_and_duplicate_409(client: TestClient) -> None:
    initial = client.get("/profiles")
    assert initial.status_code == 200
    assert len(initial.json()["profiles"]) == 1
    assert initial.json()["profiles"][0]["id"] == "default"

    created = client.post(
        "/profiles",
        json={"server": "s1.sfgame.pl", "name": "HeroOne", "class": "mage"},
    )
    assert created.status_code == 201
    p1 = created.json()
    assert p1["server"] == "s1.sfgame.pl"
    assert p1["name"] == "HeroOne"
    assert p1["class_code"] == "mage"

    dup = client.post(
        "/profiles",
        json={"server": "s1.sfgame.pl", "name": "HeroOne"},
    )
    assert dup.status_code == 409

    listed = client.get("/profiles").json()["profiles"]
    assert any(p["id"] == p1["id"] for p in listed)


def test_two_profiles_independent_progress_and_reset(client: TestClient) -> None:
    p1 = client.post("/profiles", json={"server": "s1.sfgame.pl", "name": "Alpha"}).json()
    p2 = client.post("/profiles", json={"server": "s1.sfgame.pl", "name": "Beta"}).json()

    # Zapis dla profilu 1 w eco i f2p
    client.post(
        "/progress",
        json={
            "profile_id": p1["id"],
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": True,
        },
    )
    client.post(
        "/progress",
        json={
            "profile_id": p1["id"],
            "stage_code": "stage_01_10",
            "variant": "f2p",
            "task_code": "t02_tavern_quests",
            "completed": True,
        },
    )
    # Zapis dla profilu 2 w eco
    client.post(
        "/progress",
        json={
            "profile_id": p2["id"],
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": True,
        },
    )

    # Reset tylko wariantu eco w profilu 1
    del_eco = client.delete("/progress", params={"profile_id": p1["id"], "variant": "eco"})
    assert del_eco.status_code == 200
    assert del_eco.json()["deleted"] == 1

    # eco w profilu 1 puste, f2p w profilu 1 nietknięte, eco w profilu 2 nietknięte
    assert (
        client.get(
            "/progress",
            params={"profile_id": p1["id"], "stage_code": "stage_01_10", "variant": "eco"},
        ).json()["items"]
        == {}
    )
    assert (
        client.get(
            "/progress",
            params={"profile_id": p1["id"], "stage_code": "stage_01_10", "variant": "f2p"},
        ).json()["items"]["t02_tavern_quests"]["completed"]
        is True
    )
    assert (
        client.get(
            "/progress",
            params={"profile_id": p2["id"], "stage_code": "stage_01_10", "variant": "eco"},
        ).json()["items"]["t01_class_and_stats"]["completed"]
        is True
    )

    # Reset całości w profilu 1
    del_all = client.delete("/progress", params={"profile_id": p1["id"]})
    assert del_all.status_code == 200
    assert del_all.json()["deleted"] == 1

    # Profil 2 nadal nietknięty
    assert (
        client.get(
            "/progress",
            params={"profile_id": p2["id"], "stage_code": "stage_01_10", "variant": "eco"},
        ).json()["items"]["t01_class_and_stats"]["completed"]
        is True
    )


def test_delete_progress_unknown_profile_returns_404(client: TestClient) -> None:
    resp = client.delete("/progress", params={"profile_id": "missing-profile-id"})
    assert resp.status_code == 404


def test_progress_without_profile_id_uses_default(client: TestClient) -> None:
    resp = client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": True,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["profile_id"] == "default"

    fetched = client.get("/progress", params={"stage_code": "stage_01_10", "variant": "eco"})
    assert fetched.status_code == 200
    assert fetched.json()["items"]["t01_class_and_stats"]["completed"] is True
