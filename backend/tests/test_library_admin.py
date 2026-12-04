import httpx
import respx
from sqlalchemy import select

from app import cli
from app.connectors.pubmed import Paper
from app.connectors.trials import Trial
from app.models import Document, DocumentChunk, IngestionRun, User
from app.services.ingestion import ingest
from tests.helpers import login, make_user, mock_literature, signup


async def seed_docs(db, llm):
    await ingest(
        db,
        llm,
        [
            Paper(pmid="1", title="Metformin lowers colorectal cancer risk", abstract="cohort"),
            Paper(pmid="2", title="Sleep deprivation and memory", abstract="hippocampus"),
        ],
        [
            Trial(
                nct_id="NCT00000003",
                title="Metformin in colorectal cancer prevention",
                status="Recruiting",
            )
        ],
        topic="seed",
        trigger="cli",
    )


async def test_library_returns_ranked_docs(app, client, db):
    await signup(client)
    await seed_docs(db, app.state.llm)
    r = await client.get("/api/library/search", params={"q": "metformin colorectal cancer"})
    assert r.status_code == 200
    hits = r.json()
    assert hits[0]["id"] in {"1", "NCT00000003"}
    assert hits[-1]["id"] == "2"
    assert all(0 <= h["score"] <= 1 for h in hits)
    assert {h["kind"] for h in hits} == {"paper", "trial"}

    only_trials = (
        await client.get("/api/library/search", params={"q": "metformin", "source": "ctgov"})
    ).json()
    assert [h["kind"] for h in only_trials] == ["trial"]


async def test_library_files_scoped_to_owner(app, client, db):
    me = await signup(client)
    other = await make_user(db, "other@example.com", "other")
    [vec] = await app.state.llm.embed(["metformin notes"], kind="document")
    for owner_id, title in ((me["id"], "my-notes.pdf"), (other.id, "their-notes.pdf")):
        doc = Document(
            source="upload",
            external_id=title,
            title=title,
            text="metformin notes",
            owner_id=owner_id,
            meta={"kind": "pdf"},
        )
        db.add(doc)
        await db.flush()
        db.add(
            DocumentChunk(document_id=doc.id, chunk_index=0, text="metformin notes", embedding=vec)
        )
    await db.commit()
    hits = (
        await client.get("/api/library/search", params={"q": "metformin", "source": "files"})
    ).json()
    assert [h["title"] for h in hits] == ["my-notes.pdf"]


async def test_library_validation(client):
    await signup(client)
    assert (await client.get("/api/library/search", params={"q": ""})).status_code == 422
    r = await client.get("/api/library/search", params={"q": "x", "source": "web"})
    assert r.status_code == 422


async def test_admin_stats_requires_admin(app, client, db):
    await signup(client)
    assert (await client.get("/api/admin/stats")).status_code == 403
    await make_user(db, "root@example.com", "root", role="admin")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as admin:
        await login(admin, "root")
        await seed_docs(db, app.state.llm)
        r = await admin.get("/api/admin/stats")
        assert r.status_code == 200
        body = r.json()
        assert body["documents_by_source"] == {"pubmed": 2, "ctgov": 1}
        assert body["embedded"] == 3 and body["users"] == 2
        assert body["global_limit"] == 300
        assert body["recent_runs"][0]["topic"] == "seed"


async def test_cli_make_admin(app, db):
    await make_user(db, "boss@example.com", "boss")
    assert await cli.make_admin(app.state.sessionmaker, "BOSS@example.com") is True
    assert await cli.make_admin(app.state.sessionmaker, "nobody@example.com") is False
    db.expire_all()
    role = (await db.execute(select(User.role).where(User.username == "boss"))).scalar_one()
    assert role == "admin"


@respx.mock
async def test_cli_ingest_records_run(app, db, settings):
    mock_literature(respx.mock)
    stats = await cli.ingest_topic(
        app.state.sessionmaker, app.state.llm, settings, "metformin cancer", limit=25
    )
    assert stats["new"] >= 3
    run = (await db.execute(select(IngestionRun))).scalar_one()
    assert run.trigger == "cli" and run.topic == "metformin cancer"


async def test_cli_embed_missing_backfills(app, db):
    from sqlalchemy import func

    app.state.llm.fail_queue["embed"] = ["rate_limit"]
    await ingest(
        db, app.state.llm, [Paper(pmid="5", title="Unembedded paper")], [], topic="t", trigger="cli"
    )
    missing = select(func.count()).select_from(Document).where(Document.embedding.is_(None))
    assert (await db.execute(missing)).scalar_one() == 1
    done = await cli.embed_missing(app.state.sessionmaker, app.state.llm, batch=10, pause=0)
    assert done == 1
    db.expire_all()
    assert (await db.execute(missing)).scalar_one() == 0
