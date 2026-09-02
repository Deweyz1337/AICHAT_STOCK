from io import StringIO
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings


class PublishLocalR1SyncTests(SimpleTestCase):
    @override_settings(
        AI_CHAT_LOCAL_STRUCTURED_R1=True,
        AI_CHAT_AUTO_SYNC_LOCAL_R1=True,
    )
    @patch("ai_knowledge.management.commands.publish_knowledge_version.call_command")
    @patch("ai_knowledge.management.commands.publish_knowledge_version.MarkdownIngestionService.publish")
    def test_published_document_triggers_bounded_projection_refresh(self, publish, nested_call):
        chunks = MagicMock()
        chunks.filter.return_value.count.return_value = 3
        publish.return_value = SimpleNamespace(
            version_id="sha256:" + "a" * 64,
            lifecycle="published",
            is_active=True,
            retrieval_acceptance="accepted",
            answer_acceptance="accepted",
            chunks=chunks,
            document=SimpleNamespace(
                tenant_key="public",
                corpus_id="corpus-v1",
            ),
        )

        output = StringIO()
        call_command(
            "publish_knowledge_version",
            version_id="sha256:" + "a" * 64,
            stdout=output,
        )

        nested_call.assert_called_once_with(
            "rebuild_local_r1_projection",
            version_id="sha256:" + "a" * 64,
            tenant_key="public",
            corpus_id="corpus-v1",
            execute=True,
            replace=True,
            stdout=ANY,
        )
        self.assertIn('"local_r1_projection_synced": true', output.getvalue())
