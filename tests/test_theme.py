"""THEME-01 contract, palette and contrast checks."""
import json
import shutil
import subprocess
from pathlib import Path

from jsonschema import ValidationError, validate

from app.validation.schema import SchemaValidator
from examples.theme_definitions import PALETTES

ROOT = Path(__file__).resolve().parent.parent


def test_theme_schema_validates_all_palettes_and_rejects_invalid():
    schema = json.loads((ROOT / "schemas" / "applicationtheme.json").read_text())
    for tid, theme in PALETTES.items():
        obj = {"@context": "https://sodea.org/context/1", "@type": "ApplicationTheme",
               "@id": tid, "slug": tid, "schemaVersion": 1, **theme}
        validate(instance=obj, schema=schema)
    bad = {"schemaVersion": 1, "name": "Bad", "appearance": "light",
           "colors": {"background": "#FFFFFF", "surface": "#FFFFFF",
                      "text": "blue", "primary": "#000000", "accent": "#000000"}}
    try:
        validate(instance=bad, schema=schema)
        assert False, "invalid colour was accepted"
    except ValidationError:
        pass


def test_validator_uses_applicationtheme_schema():
    v = SchemaValidator(str(ROOT / "schemas"), strict=False)
    base = {"@context": "https://sodea.org/context/1", "@type": "ApplicationTheme",
            "@id": "themes/parchment", "schemaVersion": 1, "name": "Parchment",
            "appearance": "light", "colors": PALETTES["themes/parchment"]["colors"]}
    v.validate(base)
    broken = dict(base)
    broken["colors"] = dict(base["colors"], background="not-a-colour")
    try:
        v.validate(broken)
        assert False, "schema did not reject invalid colour"
    except ValidationError:
        pass


def test_all_six_palettes_pass_contrast_report():
    import sys
    sys.path.insert(0, str(ROOT / "examples"))
    import theme_contrast_report as rep
    text, failures = rep.report()
    assert failures == [], failures
    for name in ("Parchment", "Glacier", "Midnight", "Graphite", "Porcelain", "Ink & Sand"):
        assert name in text


def test_theme_js_resolver_contract():
    node = shutil.which("node")
    if not node:
        return
    res = subprocess.run([node, str(ROOT / "tests" / "theme_js_test.js")],
                         capture_output=True, text=True, cwd=str(ROOT))
    assert res.returncode == 0, res.stderr + res.stdout
    assert "theme.js tests passed" in res.stdout
