"""Serve the tech feed ai-company collects from engineering blogs and communities, as published.

No model writes or chooses anything here. The news list, its unseen count and its notifications never read this file.
"""

import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, HttpUrl

from app.routers.market_desk import Edition, NewsSeen
from datastore import desk_news as news_store
from datastore import storage
from module.kr_intraday import KST

router = APIRouter(prefix="/market-desk/tech", tags=["market desk"])
logger = logging.getLogger(__name__)

# Feeds are read every ten minutes and published every five.
LATE = timedelta(minutes=60)
# A feed often fails for an hour and recovers. A whole day means its address or format has changed.
STOPPED = timedelta(hours=24)


class Source(BaseModel):
    id: str
    publisher: str
    last_success: AwareDatetime | None


class Post(BaseModel):
    source: str
    title: str = Field(min_length=1)
    summary: str
    url: HttpUrl
    published_at: AwareDatetime
    # When the feed delivered it. Publishers often date a post hours before it appears.
    received_at: AwareDatetime


class TechEdition(Edition):
    sources: list[Source]
    items: list


def _posts(edition):
    """Valid posts of registered sources, last delivered first. One malformed post does not take the others with it."""
    registered = {source.id for source in edition.sources}
    posts = []
    for item in edition.items:
        try:
            post = Post.model_validate(item)
        except ValueError:
            post = None
        if post is None or post.source not in registered:
            logger.warning("테크 피드 형식 오류 — 한 건 제외: %s", item.get("url") if isinstance(item, dict) else None)
        else:
            posts.append((post.received_at, item))
    return [item for _, item in sorted(posts, key=lambda entry: entry[0], reverse=True)]


@router.get("")
def get_tech_feed():
    try:
        raw = storage.read_json("market_desk", "tech.json")
        edition = TechEdition.model_validate(raw)
    except FileNotFoundError:
        return {"state": "awaiting", "checked_at": None, "items": [], "sources": [], "seen_through": None}
    except Exception:
        logger.exception("테크 피드 발행본 조회 실패")
        raise HTTPException(503, "테크 피드를 불러올 수 없습니다.") from None
    seen = news_store.load_seen_through(news_store.TECH_SEEN_FILE)
    return {"state": "stale" if datetime.now(KST) - edition.checked_at > LATE else "ready",
            "checked_at": raw["checked_at"], "items": _posts(edition),
            # Measured against the last successful read of any source, so a stopped collector is not twelve stopped sources.
            "sources": [{**source.model_dump(), "stopped": source.last_success is None
                         or edition.checked_at - source.last_success > STOPPED} for source in edition.sources],
            "seen_through": seen.isoformat() if seen else None}


@router.put("/seen")
def acknowledge_tech_feed(request: NewsSeen):
    through = min(request.through, datetime.now(KST))
    return {"seen_through": news_store.save_seen_through(through, news_store.TECH_SEEN_FILE).isoformat()}
