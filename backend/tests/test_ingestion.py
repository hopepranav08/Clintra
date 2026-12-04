from sqlalchemy import func, select

from app.connectors.pubmed import Paper
from app.connectors.trials import Trial
from app.llm.fake import FakeLLM
from app.models import Document, IngestionRun
from app.services.ingestion import ingest, validate_paper, validate_trial
from app.services.ranking import document_to_ref, rank_documents


def paper(pmid: str, title: str, abstract: str = "", year: int | None = 2020, doi=None) -> Paper:
    return Paper(
        pmid=pmid,
        title=title,
        abstract=abstract,
        year=year,
        doi=doi,
        authors=["Smith J", "Lee K"],
        journal="J Test",
    )


def trial(nct: str, title: str) -> Trial:
    return Trial(
        nct_id=nct,
        title=title,
        status="Recruiting",
        phase="Phase 2",
        summary="A trial summary.",
        start_date="2021-03",
    )


def test_validate_paper_rules():
    assert validate_paper(paper("123", "Fine")) is None
    assert validate_paper(paper("12a", "Bad id")) == "invalid_pmid"
    assert validate_paper(paper("123", "  ")) == "missing_title"
    assert validate_paper(paper("123", "Old", year=1700)) == "invalid_year"
    assert validate_trial(trial("NCT01234567", "Ok")) is None
    assert validate_trial(trial("NCT123", "Bad")) == "invalid_nct_id"


async def test_ingest_rejects_invalid_and_counts(db):
    llm = FakeLLM()
    result = await ingest(
        db,
        llm,
        [paper("1", "Metformin and cancer"), paper("x2", "bad"), paper("3", "", "no title")],
        [trial("NCT00000001", "Metformin trial"), trial("BAD", "bad")],
        topic="metformin cancer",
        trigger="search",
    )
    assert [d.external_id for d in result.documents] == ["1", "NCT00000001"]
    assert result.stats["fetched"] == 5
    assert result.stats["rejected"] == 3
    assert result.stats["new"] == 2
    assert result.stats["embedded"] == 2


async def test_ingest_dedupes_existing_and_skips_reembedding(db):
    llm = FakeLLM()
    batch = [paper("10", "Aspirin and colorectal cancer"), paper("10", "Aspirin duplicate")]
    first = await ingest(db, llm, batch, [], topic="aspirin", trigger="search")
    assert len(first.documents) == 1 and first.stats["duplicates"] == 1
    embedded_before = llm.embedded_texts

    second = await ingest(
        db,
        llm,
        [paper("10", "Aspirin and colorectal cancer")],
        [],
        topic="aspirin",
        trigger="search",
    )
    assert second.documents[0].id == first.documents[0].id
    assert second.stats["new"] == 0
    assert llm.embedded_texts == embedded_before
    total = (await db.execute(select(func.count()).select_from(Document))).scalar_one()
    assert total == 1


async def test_ingest_dedupes_by_doi(db):
    llm = FakeLLM()
    result = await ingest(
        db,
        llm,
        [paper("20", "A", doi="10.1/x"), paper("21", "A again", doi="10.1/X")],
        [],
        topic="t",
        trigger="search",
    )
    assert len(result.documents) == 1
    assert result.stats["duplicates"] == 1


async def test_ingest_records_run_stats(db):
    await ingest(db, FakeLLM(), [paper("30", "Statins")], [], topic="statins", trigger="cli")
    run = (await db.execute(select(IngestionRun))).scalar_one()
    assert run.topic == "statins" and run.trigger == "cli"
    assert run.status == "ok" and run.finished_at is not None
    assert set(run.stats) >= {"fetched", "valid", "rejected", "new", "duplicates", "embedded"}


async def test_ingest_survives_embedding_failure(db):
    llm = FakeLLM()
    llm.fail_next = "rate_limit"
    result = await ingest(db, llm, [paper("40", "Insulin")], [], topic="insulin", trigger="search")
    assert len(result.documents) == 1
    assert result.documents[0].embedding is None
    run = (await db.execute(select(IngestionRun))).scalar_one()
    assert run.status == "partial"


async def test_rank_documents_orders_by_similarity(db):
    llm = FakeLLM()
    result = await ingest(
        db,
        llm,
        [
            paper("50", "Crystal structure of a bacterial kinase", "protein folding x-ray"),
            paper("51", "Metformin reduces colorectal cancer risk", "metformin cancer cohort"),
            paper("52", "Sleep and memory consolidation", "hippocampus sleep"),
        ],
        [],
        topic="t",
        trigger="search",
    )
    [qvec] = await llm.embed(["metformin colorectal cancer"], kind="query")
    ranked = await rank_documents(db, qvec, [d.id for d in result.documents], "pubmed", k=2)
    assert ranked[0].external_id == "51"
    assert len(ranked) == 2


async def test_rank_documents_without_query_vector_keeps_order(db):
    result = await ingest(
        db, FakeLLM(), [paper("60", "A"), paper("61", "B")], [], topic="t", trigger="search"
    )
    ids = [d.id for d in result.documents]
    ranked = await rank_documents(db, None, list(reversed(ids)), "pubmed", k=5)
    assert [d.id for d in ranked] == list(reversed(ids))


async def test_document_to_ref(db):
    result = await ingest(
        db,
        FakeLLM(),
        [paper("70", "Title", "Abstract " * 100)],
        [trial("NCT00000070", "Trial title")],
        topic="t",
        trigger="search",
    )
    p_ref = document_to_ref(result.documents[0], 1)
    assert p_ref.kind == "paper" and p_ref.n == 1 and p_ref.id == "70"
    assert p_ref.venue == "J Test" and p_ref.year == 2020
    assert len(p_ref.snippet) <= 400
    t_ref = document_to_ref(result.documents[1], 2)
    assert t_ref.kind == "trial" and t_ref.venue.startswith("Recruiting")


async def test_ref_carries_longer_context_for_prompt_only(db):
    from app.llm.prompts import render_sources

    long_abstract = "Finding sentence. " * 120  # ~2,100 chars
    result = await ingest(
        db, FakeLLM(), [paper("80", "T", long_abstract)], [], topic="t", trigger="search"
    )
    ref = document_to_ref(result.documents[0], 1)
    assert 1000 < len(ref.context) <= 1500
    assert "context" not in ref.model_dump()
    assert ref.context[:900] in render_sources([ref])
