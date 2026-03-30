# tests/test_api.py

def test_lookup_endpoint(client_with_data):
    response = client_with_data.get("/api/lookup/DEU.32.8")
    assert response.status_code == 200
    data = response.json()
    assert data["reference"]["book"] == "DEU"
    assert data["mt"] is not None
    assert data["lxx"] is not None
    assert data["divergence"] is not None


def test_lookup_invalid_reference(client_with_data):
    response = client_with_data.get("/api/lookup/INVALID")
    assert response.status_code == 400


def test_divergences_endpoint(client_with_data):
    response = client_with_data.get("/api/divergences")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1


def test_divergence_single(client_with_data):
    response = client_with_data.get("/api/divergence/DEU.32.8")
    assert response.status_code == 200
    data = response.json()
    assert data["category"] == "divine_council"


def test_stats_endpoint(client_with_data):
    response = client_with_data.get("/api/stats")
    assert response.status_code == 200
    data = response.json()
    assert "total" in data


def test_static_index(client_with_data):
    """Root should serve index.html (or 404 if file doesn't exist yet)."""
    response = client_with_data.get("/")
    # Will be 404 until we create index.html in Task 15
    assert response.status_code in (200, 404)


# ── Word Study API tests ─────────────────────────────────────────────────────

def test_word_study_endpoint(client_with_data):
    """GET /api/word/H430 returns word study data with total_occurrences."""
    response = client_with_data.get("/api/word/H430")
    assert response.status_code == 200
    data = response.json()
    assert "total_occurrences" in data
    assert data["strongs"] == "H430"
    assert data["total_occurrences"] >= 1


def test_word_study_pagination(client_with_data):
    """GET /api/word/H430?limit=1&offset=0 respects pagination."""
    response = client_with_data.get("/api/word/H430?limit=1&offset=0")
    assert response.status_code == 200
    data = response.json()
    assert len(data["occurrences"]) <= 1


def test_reverse_map_endpoint(client_with_data):
    """GET /api/reverse-map/H430 returns translations or note."""
    response = client_with_data.get("/api/reverse-map/H430")
    assert response.status_code == 200
    data = response.json()
    assert "translations" in data or "note" in data


def test_concepts_list_endpoint(client_with_data):
    """GET /api/concepts returns list with >= 5 items."""
    response = client_with_data.get("/api/concepts")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 5


def test_concept_study_endpoint(client_with_data):
    """GET /api/concept/divine_beings returns concept data."""
    response = client_with_data.get("/api/concept/divine_beings")
    assert response.status_code == 200
    data = response.json()
    assert data["concept"] == "divine_beings"


def test_concept_study_not_found(client_with_data):
    """GET /api/concept/nonexistent returns 404."""
    response = client_with_data.get("/api/concept/nonexistent_concept_xyz")
    assert response.status_code == 404


# ── Claims API tests ─────────────────────────────────────────────────────────

def test_claims_create(client_with_data):
    """POST /api/claims creates a claim and returns its id."""
    response = client_with_data.post(
        "/api/claims",
        json={"claim": "Elohim in Gen 1 refers to a divine council", "category": "theology"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["id"] >= 1


def test_claims_list(client_with_data):
    """GET /api/claims returns a list."""
    # Create a claim first
    client_with_data.post("/api/claims", json={"claim": "Test claim for listing"})
    response = client_with_data.get("/api/claims")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1


def test_claims_undertested(client_with_data):
    """GET /api/claims/undertested returns a list."""
    # Create a claim with no coverage (automatically undertested)
    client_with_data.post("/api/claims", json={"claim": "Undertested claim"})
    response = client_with_data.get("/api/claims/undertested")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1


def test_claims_status(client_with_data):
    """GET /api/claims/{id} returns full claim status."""
    create = client_with_data.post(
        "/api/claims", json={"claim": "Status test claim"}
    )
    claim_id = create.json()["id"]
    response = client_with_data.get(f"/api/claims/{claim_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == claim_id
    assert data["claim"] == "Status test claim"


def test_claims_status_not_found(client_with_data):
    """GET /api/claims/99999 returns 404."""
    response = client_with_data.get("/api/claims/99999")
    assert response.status_code == 404


def test_claims_add_coverage(client_with_data):
    """POST /api/claims/{id}/coverage adds a coverage entry."""
    create = client_with_data.post(
        "/api/claims", json={"claim": "Coverage test claim"}
    )
    claim_id = create.json()["id"]
    response = client_with_data.post(
        f"/api/claims/{claim_id}/coverage",
        json={"reference": "GEN.1.1"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["claim_id"] == claim_id
    assert data["reference"] == "GEN.1.1"


def test_claims_auto_coverage(client_with_data):
    """POST /api/claims/{id}/auto-coverage finds passages by gloss terms."""
    create = client_with_data.post(
        "/api/claims", json={"claim": "Auto coverage test"}
    )
    claim_id = create.json()["id"]
    response = client_with_data.post(
        f"/api/claims/{claim_id}/auto-coverage",
        json={"terms": ["God"]},
    )
    assert response.status_code == 200
    data = response.json()
    assert "added" in data
    assert data["added"] >= 1


def test_claims_examine(client_with_data):
    """POST /api/claims/{id}/examine records an examination."""
    create = client_with_data.post(
        "/api/claims", json={"claim": "Examine test claim"}
    )
    claim_id = create.json()["id"]
    # Add coverage first
    client_with_data.post(
        f"/api/claims/{claim_id}/coverage",
        json={"reference": "GEN.1.1"},
    )
    # Examine it
    response = client_with_data.post(
        f"/api/claims/{claim_id}/examine",
        json={
            "reference": "GEN.1.1",
            "direction": "supports",
            "analysis": "The word elohim here is plural",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["claim_id"] == claim_id


def test_claims_coverage_report(client_with_data):
    """GET /api/claims/{id}/coverage returns coverage breakdown."""
    create = client_with_data.post(
        "/api/claims", json={"claim": "Coverage report test"}
    )
    claim_id = create.json()["id"]
    client_with_data.post(
        f"/api/claims/{claim_id}/coverage",
        json={"reference": "GEN.1.1"},
    )
    response = client_with_data.get(f"/api/claims/{claim_id}/coverage")
    assert response.status_code == 200
    data = response.json()
    assert data["claim_id"] == claim_id
    assert data["total_passages"] >= 1
