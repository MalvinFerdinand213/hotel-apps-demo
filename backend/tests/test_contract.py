import copy
import json
import os

import pytest
from pydantic import ValidationError

from app.schemas import ProfileResult

SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema")


def load(name):
    return json.load(open(os.path.join(SCHEMA, name)))


@pytest.mark.parametrize("name", ["example_result.json", "example_result_with_photos.json"])
def test_contoh_valid(name):
    ProfileResult.model_validate(load(name))


def test_skema_json_ada():
    assert "properties" in load("profile_result.schema.json")


def bad(mut):
    d = copy.deepcopy(load("example_result.json"))
    mut(d)
    with pytest.raises(ValidationError):
        ProfileResult.model_validate(d)


def test_probs_tidak_berjumlah_satu():
    bad(lambda d: d["estimate"]["probs"].update({"1": 0.9}))


def test_probs_kunci_salah():
    bad(lambda d: d["estimate"]["probs"].pop("5"))


def test_tier_hat_bukan_tertinggi():
    bad(lambda d: d["estimate"].update(tier_hat=1 if d["estimate"]["tier_hat"] != 1 else 5))


def test_driver_merujuk_fitur_tak_ada():
    bad(lambda d: d["drivers"].append({"feature_id": "tidak_ada", "contribution": 0.1}))


def test_kuartil_tidak_berurutan():
    bad(lambda d: d["features"][0]["own_tier"].update(q25=0.9, median=0.1, q75=0.2))


def test_kontribusi_nan():
    bad(lambda d: d["drivers"][0].update(contribution=float("nan")))


def test_kunci_tambahan_ditolak():
    bad(lambda d: d.update(sembarang=1))


def test_id_fitur_kembar():
    bad(lambda d: d["features"].append(copy.deepcopy(d["features"][0])))
