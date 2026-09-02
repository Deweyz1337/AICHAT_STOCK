"""Route R2 knowledge models to their configured database alias."""

from __future__ import annotations

from django.conf import settings


def knowledge_database_alias() -> str:
    return str(getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", "default"))


class AIKnowledgeDatabaseRouter:
    app_label = "ai_knowledge"

    def db_for_read(self, model, **hints):
        if model._meta.app_label == self.app_label:
            return knowledge_database_alias()
        return None

    def db_for_write(self, model, **hints):
        if model._meta.app_label == self.app_label:
            return knowledge_database_alias()
        return None

    def allow_relation(self, obj1, obj2, **hints):
        labels = {obj1._meta.app_label, obj2._meta.app_label}
        if self.app_label in labels:
            return labels == {self.app_label}
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        alias = knowledge_database_alias()
        if app_label == self.app_label:
            return db == alias
        if db == alias and alias != "default":
            return False
        return None
