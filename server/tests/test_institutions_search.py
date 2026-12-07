import hashlib
import io
import json

from botocore.exceptions import ClientError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.institutions import router
from datastore import institutions as store
from module import institutions_extraction as extraction
from module import institutions_search as search
from module.institutions_analyst import analysis_key

BUCKET = "memory"
PARSER = "pypdf-test"


class IndexS3:
    def __init__(self):
        self.objects = {}
        self.metadata = {}
        self.reads = []

    def head_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"Metadata": self.metadata}

    def get_object(self, *, Bucket, Key):
        self.reads.append(Key)
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, *, Bucket, Key, Body, Metadata, **kwargs):
        assert Key == search.INDEX_KEY
        self.objects[Key] = Body.read()
        self.metadata = Metadata


def _doc(s3, name, body, *, topics=None, korea=None, verified=True, summary=None, **overrides):
    sha = hashlib.sha256(body.encode()).hexdigest()
    item = {
        "doc_id": name,
        "firm": "Goldman Sachs",
        "series_id": "gs-research",
        "series_title": "Research",
        "title": "Macro Outlook " + name,
        "latest_sha": sha,
        "parser_version": PARSER,
        "text_status": "ok",
        "display": "full",
        "ai_use": "allowed",
        "analysis_status": "pending",
        **overrides,
    }
    if topics is not None:
        item.update(
            analysis_status="ok",
            analysis_key=analysis_key(item),
            topics=topics,
            korea=korea,
        )
        if not verified:
            item["analysis_key"] = item["analysis_key"].replace(
                extraction.PROMPT_VERSION, "unverified"
            )
        s3.objects[f"app/institutions/views/{sha}.json"] = json.dumps(
            {
                "key": item["analysis_key"],
                "prompt_version": extraction.PROMPT_VERSION,
                "summary": [{"text": summary}] if summary else [],
            }
        ).encode()
    s3.objects[f"app/institutions/text/{sha}.json"] = json.dumps(
        {
            "schema_version": 1,
            "sha256": sha,
            "parser_version": PARSER,
            "status": "ok",
            "pages": [body],
        }
    ).encode()
    return item


def _publish(s3, tmp_path, items, **kwargs):
    receipt = search.refresh(s3=s3, bucket=BUCKET, documents=items, budget_seconds=10, **kwargs)
    path = tmp_path.joinpath(*search.INDEX_PARTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(s3.objects[search.INDEX_KEY])
    return path, receipt


def test_body_search_and_reviewed_korean_fields_share_the_normal_list_route(monkeypatch, tmp_path):
    s3 = IndexS3()
    original = _doc(s3, "original", "We see core PCE slowing by year-end.")
    tagged = _doc(
        s3,
        "tagged",
        "A note on foreign markets.",
        topics=["inflation"],
        korea=True,
        summary="변동성이 줄어드는 구간입니다.",
    )
    unverified = _doc(
        s3,
        "unverified",
        "A separate market update.",
        topics=["inflation"],
        korea=False,
        verified=False,
        summary="공개전 검토 문구",
    )
    limited = _doc(s3, "limited", "restricted text", display="link_only")
    metadata_only = _doc(s3, "metadata", "metadata only text", ai_use="metadata_only")
    confirms_no_korea = _doc(s3, "other", "Another market note.", topics=["credit"], korea=False)
    items = [original, tagged, unverified, limited, metadata_only, confirms_no_korea]

    _, receipt = _publish(s3, tmp_path, items)
    assert receipt == {"indexed": 4, "pending": 0, "read_errors": 0, "wrote": True}
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setattr(
        store,
        "load_documents",
        lambda: {"generated_at": "2026-12-04", "documents": items},
    )
    monkeypatch.setattr(store, "doc_states", dict)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    def get(**params):
        result = client.get("/institutions/docs", params=params)
        assert result.status_code == 200
        return result.json()

    for query in ("core PCE", "근원 PCE", "골드만삭스 근원 PCE"):
        result = get(q=query)
        assert result["body_search_ready"]
        assert [row["doc_id"] for row in result["items"]] == ["original"]

    assert get(q="변동성")["items"][0]["doc_id"] == "tagged"
    assert get(q="restricted")["total"] == 0
    assert get(q="metadata only text")["total"] == 0
    assert get(q="공개전 검토 문구")["total"] == 0
    assert get(q="core OR {missing}")["total"] == 0
    assert [row["doc_id"] for row in get(korea="false")["items"]] == ["other"]
    result = get(topic="inflation", korea="true")
    assert [row["doc_id"] for row in result["items"]] == ["tagged"]
    assert result["items"][0]["topics"] == [{"id": "inflation", "name": "인플레이션"}]
    assert result["items"][0]["korea"] is True
    assert client.get("/institutions/docs", params={"topic": "not-a-topic"}).status_code == 422


def test_refresh_skips_unchanged_rows_and_never_serves_an_old_revision(tmp_path):
    s3 = IndexS3()
    original = _doc(s3, "document", "Earlier forecast")
    kept = _doc(s3, "kept", "Another source")
    path, _ = _publish(s3, tmp_path, [original, kept])
    s3.reads.clear()
    unchanged = search.refresh(s3=s3, bucket=BUCKET, documents=[original, kept], budget_seconds=10)
    assert not unchanged["wrote"] and s3.reads == []

    revised = _doc(s3, "document", "Revised forecast")
    revised_body_key = f"app/institutions/text/{revised['latest_sha']}.json"
    recovered_body = s3.objects.pop(revised_body_key)
    _, pending = _publish(s3, tmp_path, [revised, kept])
    assert pending["pending"] == pending["read_errors"] == 1
    assert not search.current_hit(revised, search.lookup(path, "earlier").get("document"))

    s3.reads.clear()
    s3.objects[revised_body_key] = recovered_body
    _, done = _publish(s3, tmp_path, [revised, kept])
    assert done["pending"] == 0
    assert s3.reads == [search.INDEX_KEY, revised_body_key]
    assert search.lookup(path, "earlier") == {}
    assert search.current_hit(revised, search.lookup(path, "revised")["document"])

    _, removed = _publish(s3, tmp_path, [{**revised, "display": "link_only"}, kept])
    assert removed["indexed"] == 1
    assert search.lookup(path, "revised") == {}


def test_s3_search_cache_uses_the_published_etag(monkeypatch):
    class Remote:
        requests = []
        etag = '"one"'

        def get_object(self, **kwargs):
            self.requests.append(kwargs)
            if kwargs.get("IfNoneMatch") == self.etag:
                raise ClientError(
                    {
                        "Error": {"Code": "304"},
                        "ResponseMetadata": {"HTTPStatusCode": 304},
                    },
                    "GetObject",
                )
            return {"ETag": self.etag, "Body": io.BytesIO(self.etag.encode())}

    reader = Remote()
    monkeypatch.setenv("APP_DATA", "s3://institutions-search-cache-test/app")
    monkeypatch.setattr(store, "_search_s3", lambda: reader)
    path = store.load_search_index(*search.INDEX_PARTS)
    assert path.read_bytes() == b'"one"'
    assert store.load_search_index(*search.INDEX_PARTS) == path
    assert reader.requests == [
        {"Bucket": "institutions-search-cache-test", "Key": search.INDEX_KEY},
        {
            "Bucket": "institutions-search-cache-test",
            "Key": search.INDEX_KEY,
            "IfNoneMatch": '"one"',
        },
    ]
    reader.etag = '"two"'
    assert store.load_search_index(*search.INDEX_PARTS).read_bytes() == b'"two"'


def test_a_reread_refreshes_the_search_row(tmp_path):
    s3 = IndexS3()
    item = _doc(
        s3,
        "reread",
        "A note on rates.",
        topics=["inflation"],
        korea=False,
        analysis_scope="excerpt",
    )
    path, _ = _publish(s3, tmp_path, [item])
    assert search.lookup(path, "quasar") == {}

    result_key = f"app/institutions/views/{item['latest_sha']}.json"
    result = json.loads(s3.objects[result_key])
    s3.objects[result_key] = json.dumps({**result, "summary": [{"text": "quasar"}]}).encode()
    path, _ = _publish(s3, tmp_path, [{**item, "analysis_scope": "full"}])

    assert search.current_hit(item, search.lookup(path, "quasar")["reread"])


def test_full_analyses_keep_their_search_rows(tmp_path):
    s3 = IndexS3()
    item = _doc(s3, "kept", "A note on credit.", topics=["credit"], korea=False)
    _publish(s3, tmp_path, [item])

    again = search.refresh(
        s3=s3, bucket=BUCKET, documents=[{**item, "analysis_scope": "full"}], budget_seconds=10
    )

    assert not again["wrote"]
