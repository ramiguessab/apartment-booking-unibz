from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def test_api_app_no_longer_serves_html_routes(client: TestClient) -> None:
    for path in [
        "/",
        "/apartments",
        "/bookings",
        "/static/style.css",
        "/apartments/1/edit",
        "/bookings/1/edit",
    ]:
        response = client.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


def test_static_frontend_files_exist_and_use_rest_api() -> None:
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    apartments_html = (FRONTEND / "apartments.html").read_text(encoding="utf-8")
    bookings_html = (FRONTEND / "bookings.html").read_text(encoding="utf-8")
    common_script = (FRONTEND / "common.js").read_text(encoding="utf-8")
    apartments_script = (FRONTEND / "apartments.js").read_text(encoding="utf-8")
    bookings_script = (FRONTEND / "bookings.js").read_text(encoding="utf-8")
    stylesheet = (FRONTEND / "style.css").read_text(encoding="utf-8")

    assert 'href="/apartments"' in index
    assert 'href="/bookings"' in index
    assert "apartments.html" not in index

    assert "id=\"add-apartment-form\"" in apartments_html
    assert "id=\"search-form\"" in apartments_html
    assert "id=\"create-booking-form\"" not in apartments_html
    assert "apartments.js" in apartments_html

    assert "id=\"create-booking-form\"" in bookings_html
    assert "id=\"booking-filter-form\"" in bookings_html
    assert "id=\"add-apartment-form\"" not in bookings_html
    assert "bookings.js" in bookings_html

    assert "/api/apartments" in common_script or "/api/apartments" in apartments_script
    assert "/api/apartments" in apartments_script
    assert "/api/apartments" in bookings_script
    assert "/api/bookings" in bookings_script
    assert "/cancel" in bookings_script
    assert "DELETE" in apartments_script
    assert "PATCH" in apartments_script
    assert "PATCH" in bookings_script
    assert "fetch(" in common_script
    assert "body {" in stylesheet


def test_nginx_config_serves_only_static_frontend_files() -> None:
    nginx = (FRONTEND / "default.conf").read_text(encoding="utf-8")

    assert "root /usr/share/nginx/html;" in nginx
    assert "try_files $uri $uri.html $uri/ /index.html;" in nginx
    assert "proxy_pass" not in nginx
    assert "api:8000" not in nginx

    dockerfile = (FRONTEND / "Dockerfile").read_text(encoding="utf-8")
    assert "from nginx" in dockerfile.lower()
    assert "COPY index.html apartments.html bookings.html" in dockerfile
    assert "COPY common.js apartments.js bookings.js style.css" in dockerfile


def test_gateway_hides_backend_topology() -> None:
    root = Path(__file__).resolve().parents[1]
    gateway = (root / "gateway" / "default.conf").read_text(encoding="utf-8")
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")

    assert "resolver 127.0.0.11" in gateway
    assert "set $web_upstream http://web:80;" in gateway
    assert "set $apartments_upstream http://apartments-api:8000;" in gateway
    assert "set $bookings_upstream http://bookings-api:8000;" in gateway
    assert "proxy_pass $apartments_upstream;" in gateway
    assert "proxy_pass $bookings_upstream;" in gateway
    assert "proxy_pass $web_upstream;" in gateway
    assert "location = /api/apartments" in gateway
    assert "location /api/apartments/" in gateway
    assert "location = /api/bookings" in gateway
    assert "location /api/bookings/" in gateway
    assert "location = /openapi.json" in gateway
    assert "location /docs" in gateway
    assert "location /redoc" in gateway
    assert "location = /health" in gateway

    assert compose.count("ports:") == 1
    assert '"8000:80"' in compose or "- 8000:80" in compose
    for service in ["apartments-api", "bookings-api", "rabbitmq"]:
        assert service in compose
    assert "booking-data:/data" in compose
    assert "APARTMENT_BOOKING_AMQP_URL" in compose


def test_env_database_path_is_used(web_database: Path) -> None:
    from services.apartments.app import create_app
    from common.events import LocalEventPublisher

    app = create_app(bus=LocalEventPublisher())
    try:
        with TestClient(app) as env_client:
            response = env_client.post(
                "/api/apartments",
                json={"name": "Sunny Loft", "address": "Via Roma 1"},
            )
    finally:
        app.state.runtime.stop()
    assert response.status_code == 201
    assert web_database.exists()


def test_api_persists_data_across_app_instances(
    tmp_path: Path, gateway_factory
) -> None:
    database = tmp_path / "persistent.db"
    with TestClient(gateway_factory(database)) as first_client:
        created = first_client.post(
            "/api/apartments",
            json={"name": "Sunny Loft", "address": "Via Roma 1"},
        )
        assert created.status_code == 201

    with TestClient(gateway_factory(database)) as second_client:
        response = second_client.get("/api/apartments")
        assert response.status_code == 200
        assert response.json() == [
            {
                "id": 1,
                "name": "Sunny Loft",
                "address": "Via Roma 1",
            }
        ]
