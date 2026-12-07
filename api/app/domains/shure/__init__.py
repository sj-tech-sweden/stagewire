"""Shure wireless integration (issue #198).

There are deliberately no SQLAlchemy models here: receivers and their per-channel
configuration live as JSON attributes on graph devices (see docs/shure-integration.md),
so the integration needs no new table or Alembic revision.
"""
