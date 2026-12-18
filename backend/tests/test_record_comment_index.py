"""Record comments are looked up by their record, so the table carries an index for it.

The PostgreSQL profile showed a sequential scan of the comment table for every comment count on a requirement list page.
This pins the index, and that the planner can use it for the exact filter the list and comment endpoints apply, so the
index cannot be dropped without a failing test.
"""

from sqlalchemy import text

from app.database import SessionLocal


def test_record_comments_are_indexed_by_record_and_the_planner_can_use_it():
    db = SessionLocal()
    try:
        columns = (
            db.execute(
                text(
                    "select a.attname from pg_index i join pg_class c on c.oid = i.indexrelid "
                    "join pg_attribute a on a.attrelid = i.indrelid and a.attnum = any(i.indkey) "
                    "where c.relname = 'ix_record_comments_record' order by array_position(i.indkey::int2[], a.attnum)"
                )
            )
            .scalars()
            .all()
        )
        assert columns == ["artefact_type", "record_id", "created_at"]
        db.execute(text("set local enable_seqscan = off"))
        plan = "\n".join(
            db.execute(
                text(
                    "explain select record_id, count(id) from record_comments "
                    "where artefact_type = 'requirement' and record_id in ('00000000-0000-0000-0000-000000000001') "
                    "group by record_id"
                )
            ).scalars()
        )
        assert "ix_record_comments_record" in plan
    finally:
        db.rollback()
        db.close()
