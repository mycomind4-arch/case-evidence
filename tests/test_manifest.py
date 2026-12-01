"""Validate the research manifest and every path it advertises."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _path(root: Path, value: Any, *, directory: bool = False) -> Path:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError("manifest paths must be non-empty relative strings")
    if "\\" in value or "\x00" in value:
        raise ValueError(f"invalid manifest path: {value!r}")
    relative = PurePosixPath(value)
    if relative.is_absolute() or relative.as_posix() != value or ".." in relative.parts:
        raise ValueError(f"manifest path must be normalized and repository-relative: {value!r}")

    base = root.resolve()
    target = root.joinpath(*relative.parts).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"manifest path escapes repository: {value!r}")
    if directory and not target.is_dir():
        raise ValueError(f"manifest directory does not exist: {value}")
    if not directory and not target.is_file():
        raise ValueError(f"manifest file does not exist: {value}")
    return target


def _iso_date(value: Any, field: str) -> None:
    if not isinstance(value, str):
        raise ValueError(f"{field} must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must use YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must use YYYY-MM-DD")


def validate_manifest(root: Path = ROOT) -> dict[str, Any]:
    data = json.loads(_path(root, "research/manifest.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest root must be an object")
    required = {
        "schema_version", "repository", "manifest_updated", "default_branch",
        "load_order", "global_files", "dossiers", "evidence_labels", "privacy",
    }
    missing = required - data.keys()
    if missing:
        raise ValueError(f"missing manifest keys: {sorted(missing)}")
    for field in ("schema_version", "repository", "default_branch"):
        if not isinstance(data[field], str) or not data[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    _iso_date(data["manifest_updated"], "manifest_updated")

    load_order = data["load_order"]
    if not isinstance(load_order, list) or not load_order:
        raise ValueError("load_order must be a non-empty list")
    for item in load_order:
        _path(root, item)

    global_files = data["global_files"]
    if not isinstance(global_files, dict) or not global_files:
        raise ValueError("global_files must be a non-empty object")
    for item in global_files.values():
        _path(root, item)

    dossiers = data["dossiers"]
    if not isinstance(dossiers, list) or not dossiers:
        raise ValueError("dossiers must be a non-empty list")
    ids: set[str] = set()
    paths: set[Path] = set()
    for dossier in dossiers:
        if not isinstance(dossier, dict):
            raise ValueError("each dossier must be an object")
        for field in ("id", "path", "brief", "title", "status", "last_verified", "sensitive"):
            if field not in dossier:
                raise ValueError(f"dossier is missing {field}")
        dossier_id = dossier["id"]
        if not isinstance(dossier_id, str) or not dossier_id.strip() or dossier_id in ids:
            raise ValueError(f"empty or duplicate dossier id: {dossier_id!r}")
        ids.add(dossier_id)

        dossier_dir = _path(root, dossier["path"], directory=True)
        if dossier_dir in paths:
            raise ValueError(f"duplicate dossier path: {dossier['path']}")
        paths.add(dossier_dir)
        for field in ("brief", "audit", "load_test"):
            if field in dossier:
                referenced = _path(root, dossier[field])
                if not referenced.is_relative_to(dossier_dir):
                    raise ValueError(f"dossier {field} must be inside its dossier directory")
        if not isinstance(dossier["title"], str) or not dossier["title"].strip():
            raise ValueError("dossier title must be non-empty")
        if not isinstance(dossier["status"], str) or not dossier["status"].strip():
            raise ValueError("dossier status must be non-empty")
        if not isinstance(dossier["sensitive"], bool):
            raise ValueError("dossier sensitive must be boolean")
        _iso_date(dossier["last_verified"], f"{dossier_id}.last_verified")

    labels = data["evidence_labels"]
    if not isinstance(labels, list) or not labels or any(not isinstance(x, str) or not x.strip() for x in labels):
        raise ValueError("evidence_labels must be a non-empty list of strings")
    if len(set(labels)) != len(labels):
        raise ValueError("evidence_labels must be unique")
    privacy = data["privacy"]
    if not isinstance(privacy, dict) or not isinstance(privacy.get("repository_is_public"), bool):
        raise ValueError("privacy.repository_is_public must be boolean")
    if not isinstance(privacy.get("do_not_store"), list) or any(
        not isinstance(x, str) or not x.strip() for x in privacy["do_not_store"]
    ):
        raise ValueError("privacy.do_not_store must be a list of non-empty strings")
    return data


def _fixture(root: Path) -> dict[str, Any]:
    files = [
        "README.md", "AGENTS.md", "docs/PORTABLE-BOOTSTRAP.md",
        "docs/OPERATING-PROTOCOL.md", "docs/BLIND-AUDIT-PROMPT.md",
        "research/INDEX.md", "research/CROSS-DOSSIER-CONNECTIONS.md",
        "CHANGELOG.md", "research/sample/BRIEF.md",
    ]
    for name in files:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture\n", encoding="utf-8")
    manifest = {
        "schema_version": "1.0", "repository": "owner/repo",
        "manifest_updated": "2026-01-02", "default_branch": "main",
        "load_order": ["README.md", "AGENTS.md", "docs/PORTABLE-BOOTSTRAP.md", "docs/OPERATING-PROTOCOL.md", "research/manifest.json", "research/INDEX.md"],
        "global_files": {"bootstrap": "docs/PORTABLE-BOOTSTRAP.md", "protocol": "docs/OPERATING-PROTOCOL.md", "blind": "docs/BLIND-AUDIT-PROMPT.md", "connections": "research/CROSS-DOSSIER-CONNECTIONS.md", "changelog": "CHANGELOG.md"},
        "dossiers": [{"id": "sample", "path": "research/sample", "brief": "research/sample/BRIEF.md", "title": "Sample", "status": "active", "last_verified": "2026-01-01", "sensitive": False}],
        "evidence_labels": ["Verified", "Unknown"],
        "privacy": {"repository_is_public": True, "do_not_store": ["credentials"]},
    }
    target = root / "research/manifest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


class ManifestValidationTests(unittest.TestCase):
    def test_current_repository_manifest_is_consistent(self) -> None:
        self.assertEqual(validate_manifest(ROOT)["repository"], "mycomind4-arch/case-evidence")

    def test_rejects_parent_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = _fixture(root)
            data["dossiers"][0]["brief"] = "research/sample/../../outside.md"
            (root / "research/manifest.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_manifest(root)

    def test_rejects_missing_referenced_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = _fixture(root)
            data["global_files"]["changelog"] = "missing/CHANGELOG.md"
            (root / "research/manifest.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_manifest(root)

    def test_rejects_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            _fixture(root)
            brief = root / "research/sample/BRIEF.md"
            brief.unlink()
            external = Path(outside) / "external.md"
            external.write_text("outside repository\n", encoding="utf-8")
            try:
                brief.symlink_to(external)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable in this environment")
            with self.assertRaises(ValueError):
                validate_manifest(root)

    def test_rejects_duplicate_dossier_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = _fixture(root)
            data["dossiers"].append(dict(data["dossiers"][0]))
            (root / "research/manifest.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_manifest(root)

    def test_rejects_non_iso_verification_date(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = _fixture(root)
            data["dossiers"][0]["last_verified"] = "11/13/2026"
            (root / "research/manifest.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_manifest(root)


if __name__ == "__main__":
    unittest.main()
