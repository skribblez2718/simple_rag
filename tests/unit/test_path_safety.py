"""Unit tests for path safety — preventing path traversal attacks."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path


class TestPathSafety:
    """Path traversal prevention for document filesystem operations."""

    UPLOAD_ROOT = Path("data/uploads")

    def test_valid_uuid_stays_within_upload_root(self) -> None:
        """A valid UUID path should resolve within data/uploads/."""
        doc_id = "550e8400-e29b-41d4-a716-446655440000"
        target = (self.UPLOAD_ROOT / doc_id).resolve()

        assert str(target).startswith(str(self.UPLOAD_ROOT.resolve()))

    def test_path_traversal_dot_dot_is_blocked(self) -> None:
        """../../etc/passwd should not resolve within data/uploads/."""
        malicious_id = "../../etc/passwd"
        # Validation: must be a valid UUID
        try:
            uuid.UUID(malicious_id)
            is_valid = True
        except ValueError:
            is_valid = False

        assert not is_valid

    def test_path_traversal_absolute_path_is_blocked(self) -> None:
        """/etc/passwd should not be accepted as a document_id."""
        malicious_id = "/etc/passwd"
        try:
            uuid.UUID(malicious_id)
            is_valid = True
        except ValueError:
            is_valid = False

        assert not is_valid

    def test_valid_uuid_with_extra_path_blocked(self) -> None:
        """UUID with appended path separator should be rejected."""
        doc_id_with_path = "550e8400-e29b-41d4-a716-446655440000/../../../etc"
        try:
            uuid.UUID(doc_id_with_path)
            is_valid = True
        except ValueError:
            is_valid = False

        assert not is_valid

    def test_resolve_stays_within_boundary(self) -> None:
        """Even if somehow resolved, the final path should be checked."""
        upload_root = Path("data/uploads").resolve()
        doc_id = "550e8400-e29b-41d4-a716-446655440000"

        # Normal case — should be fine
        target = (upload_root / doc_id).resolve()
        assert str(target).startswith(str(upload_root))

        # If doc_id was not validated, resolve wouldn't help with path traversal
        # This test verifies the resolve check pattern
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir).resolve()
            safe_path = (root / doc_id / "original.pdf").resolve()
            assert str(safe_path).startswith(str(root))
            assert safe_path.parent.name == doc_id

    def test_interpolated_path_with_null_byte_blocked(self) -> None:
        """Null byte injection should not escape upload root."""
        malicious_id = "550e8400-e29b-41d4-a716-446655440000\x00/etc/passwd"
        try:
            uuid.UUID(malicious_id)
            is_valid = True
        except ValueError:
            is_valid = False

        assert not is_valid
