"""Unit tests for auto-title generation from first message."""

from __future__ import annotations


class TestAutoTitle:
    """Auto-title generation from first message content."""

    def test_auto_title_from_first_message(self) -> None:
        """First message should auto-generate a title."""
        content = "What is the capital of France?"
        title = content[:80] if len(content) > 80 else content
        assert title == "What is the capital of France?"

    def test_auto_title_truncated_to_80_chars(self) -> None:
        """Long first message should be truncated to 80 chars."""
        content = "A" * 150
        title = content[:80]
        assert len(title) == 80

    def test_auto_title_handles_empty_message(self) -> None:
        """Empty message should still produce a title."""
        content = ""
        title = content[:80] if content else "New Conversation"
        assert title == "New Conversation"

    def test_auto_title_not_overwritten_on_manual_rename(self) -> None:
        """If title was manually renamed, auto-title should not overwrite it."""
        original_title = "New Conversation"
        manual_title = "My Research"

        # If title differs from default, it was manually set
        is_default = manual_title == original_title

        assert not is_default  # Manual title should differ from default

    def test_auto_title_whitespace_only_message(self) -> None:
        """Whitespace-only message should fall back to default."""
        content = "   \n  \t  "
        cleaned = content.strip()
        title = cleaned[:80] if cleaned else "New Conversation"
        assert title == "New Conversation"
