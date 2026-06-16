"""Tests for the IR validator — both schema-level and semantic constraints."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2]))
from ir.validate import validate_ir

EXAMPLES = Path(__file__).parents[1] / "examples"


def test_fraud_detection_valid():
    ok, errors = validate_ir(EXAMPLES / "fraud_detection.json")
    assert ok, errors


def test_branching_pipeline_valid():
    ok, errors = validate_ir(EXAMPLES / "branching_pipeline.json")
    assert ok, errors


def test_invalid_example_rejected():
    ok, errors = validate_ir(EXAMPLES / "invalid_example.json")
    assert not ok
    assert any("pipeline" in e or "image" in e or "config" in e for e in errors)


def _make_ir(**overrides) -> dict:
    base = {
        "version": "1",
        "pipeline": "test-pipeline",
        "nodes": [
            {"id": "src", "type": "source", "kind": "file", "config": {"path": "s3://b/d/"}},
            {
                "id": "clean",
                "type": "transform",
                "image": "img@sha256:" + "a" * 64,
                "inputs": ["src"],
            },
            {"id": "out", "type": "sink", "kind": "postgres", "inputs": ["clean"], "config": {"host": "h", "table": "t"}},
        ],
    }
    base.update(overrides)
    return base


def test_minimal_valid_ir(tmp_path):
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(_make_ir()))
    ok, errors = validate_ir(p)
    assert ok, errors


def test_missing_version_rejected(tmp_path):
    ir = _make_ir()
    del ir["version"]
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok


def test_bad_pipeline_name_rejected(tmp_path):
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(_make_ir(pipeline="Bad_Name")))
    ok, errors = validate_ir(p)
    assert not ok


def test_transform_missing_image_rejected(tmp_path):
    ir = _make_ir()
    ir["nodes"][1] = {"id": "clean", "type": "transform", "inputs": ["src"]}
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok


def test_transform_image_without_digest_rejected(tmp_path):
    ir = _make_ir()
    ir["nodes"][1]["image"] = "myimage:latest"
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok


def test_unknown_input_edge_rejected(tmp_path):
    ir = _make_ir()
    ir["nodes"][1]["inputs"] = ["does_not_exist"]
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok
    assert any("unknown input" in e for e in errors)


def test_duplicate_node_id_rejected(tmp_path):
    ir = _make_ir()
    ir["nodes"].append(ir["nodes"][0].copy())
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok
    assert any("duplicate" in e for e in errors)


def test_no_source_rejected(tmp_path):
    ir = _make_ir()
    ir["nodes"][0]["type"] = "transform"
    ir["nodes"][0]["image"] = "img@sha256:" + "b" * 64
    ir["nodes"][0]["inputs"] = []
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(ir))
    ok, errors = validate_ir(p)
    assert not ok


def test_schedule_valid_cron(tmp_path):
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(_make_ir(schedule="0 6 * * *")))
    ok, errors = validate_ir(p)
    assert ok, errors


def test_schedule_invalid_cron_rejected(tmp_path):
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(_make_ir(schedule="not-a-cron")))
    ok, errors = validate_ir(p)
    assert not ok
