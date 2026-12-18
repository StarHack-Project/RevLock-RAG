"""Drop chunks that must not be answered from: wrong equipment, non-active, or an older active revision."""


def revision_lock(chunks, equipment_id, revision=None):
    """Return (kept, dropped). With revision=None the newest active revision (by effective_date) wins."""
    pool = [c for c in chunks if c["equipment_id"] == equipment_id and c["status"] == "active"]
    manual = [c for c in pool if c.get("source_type", "manual") == "manual"]  # a field note must never pick the revision
    if revision is None and (manual or pool):
        revision = max(manual or pool, key=lambda c: c["effective_date"])["revision"]
    kept = [c for c in pool if c["revision"] == revision]
    kept_ids = {id(c) for c in kept}
    return kept, [c for c in chunks if id(c) not in kept_ids]
