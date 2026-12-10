"""Checks for public SEO discovery endpoints and metadata."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_sitemap_is_public_and_lists_only_approved_vehicle_pages():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '@app.get("/sitemap.xml")' in source
    assert 'filter_by(status="Approved")' in source
    assert 'url_for("cars.car_details", car_id=car.id)' in source
    assert 'Sitemap: https://carvionmotors.co.ke/sitemap.xml' in source


def test_base_template_has_description_and_canonical_url():
    source = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert 'name="description"' in source
    assert 'rel="canonical"' in source
    assert 'property="og:title"' in source
