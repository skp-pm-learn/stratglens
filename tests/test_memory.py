import uuid

from app.memory import HashingEmbedder, MemoryStore


def make_store() -> MemoryStore:
    # Ephemeral in-memory Chroma client (no persistence, no network).
    # chromadb's EphemeralClient is a process-wide singleton, so use a unique
    # collection name per store to keep tests isolated from one another.
    return MemoryStore(collection_name=f"test_{uuid.uuid4().hex}")


def test_embedder_is_deterministic_and_normalized():
    emb = HashingEmbedder(dim=128)
    v1 = emb.embed_one("competitor pricing strategy")
    v2 = emb.embed_one("competitor pricing strategy")
    assert v1 == v2
    norm = sum(x * x for x in v1) ** 0.5
    assert abs(norm - 1.0) < 1e-9


def test_write_and_search_recalls_relevant_item():
    store = make_store()
    store.write("fact", "acme", "Acme Corp sells a cloud data warehouse with SQL analytics.")
    store.write("fact", "globex", "Globex builds consumer fitness wearables and heart-rate apps.")

    hits = store.search("data warehouse analytics platform", k=1)
    assert hits, "expected at least one hit"
    assert hits[0].key == "acme"
    assert hits[0].score > 0.0


def test_search_filters_by_kind():
    store = make_store()
    store.write("capability_profile", "self", "Realtime streaming ingestion and dashboards.")
    store.write("competitor_dossier", "rival", "Realtime streaming ingestion and dashboards.")

    hits = store.search("streaming ingestion", kind="competitor_dossier", k=5)
    assert hits
    assert all(h.kind == "competitor_dossier" for h in hits)


def test_write_dedups_near_identical_same_kind():
    store = make_store()
    text = "Observability platform with traces, metrics, and logs."
    id1 = store.write("fact", "obs", text)
    id2 = store.write("fact", "obs", text)  # identical -> update in place
    assert id1 == id2
    assert store.count() == 1


def test_consolidate_removes_duplicates():
    store = make_store()
    text = "Vector database for semantic search over embeddings."
    # Bypass write-time dedup by using distinct keys so both rows are added.
    store.write("fact", "a", text, dedup_threshold=1.01)
    store.write("fact", "b", text, dedup_threshold=1.01)
    assert store.count() == 2
    removed = store.consolidate(kind="fact")
    assert removed == 1
    assert store.count() == 1
