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
