import logging
import sqlite3
import time
from collections.abc import Iterator
from typing import Annotated, Any, TypedDict

import feedparser

from talkpipe.chatterlang import registry
from talkpipe.pipe import core
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import ConfiguredBy, Content, Meta, UrlStr, declare_io
from talkpipe.util.config import get_config
from talkpipe.util.constants import RSS_URL


class RssItem(TypedDict):
    """One feed entry, as the ``rss`` source emits it (a plain dictionary)."""

    title: Annotated[str, "Headline of the entry", Content()]
    link: Annotated[UrlStr, "URL of the entry", Meta()]
    published: Annotated[str, "Publication date as the feed gives it", Meta()]
    summary: Annotated[str, "Summary or body of the entry", Content(primary=True)]
    author: Annotated[str, "Author of the entry", Meta()]


logger = logging.getLogger(__name__)


def _warn_if_unreadable(url: str, feed: Any) -> None:
    """Log a warning when a poll could not read the feed (an HTTP error or a
    document that is not a feed). feedparser reports both without raising, so
    without this a wrong address looks like a feed with nothing new in it."""
    status = feed.get("status")
    if isinstance(status, int) and status >= 400:
        logger.warning(f"Could not read the RSS feed at {url}: HTTP status {status}")
    elif feed.get("bozo") and not feed.get("entries"):
        logger.warning(
            f"Could not read the RSS feed at {url}: {feed.get('bozo_exception')}"
        )


def rss_monitor(
    url: str, db_path: str = ":memory:", poll_interval_minutes: int = 60
) -> Iterator[dict[str, Any]]:
    """Monitor an RSS feed URL and yield new items as they are published.

    This function continuously polls an RSS feed at specified intervals, tracks seen items
    using a SQLite database, and yields new items as dictionaries. It can run indefinitely
    or make a single poll based on the poll_interval_minutes parameter.

    Args:
        url (str): The URL of the RSS feed to monitor
        db_path (str, optional): Path to SQLite database file. Defaults to ':memory:' for in-memory database
        poll_interval_minutes (int, optional): Minutes between feed polls. Use -1 for single poll. Defaults to 60

    Yields:
        dict: Dictionary containing item details with keys:
            - title (str): Item title
            - link (str): Item URL/link
            - published (str): Publication date/time
            - summary (str): Item summary/description
            - author (str): Item author

    Note:
        - Uses SQLite to track seen items and prevent duplicate processing
        - Stores full content in database but doesn't include it in yielded dictionary
        - Items without links are skipped
        - All RSS fields are optional; missing fields will be empty strings
    """

    # Connect to (or create) the SQLite database.
    logger.debug(f"Connecting to database at {db_path}")
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()

        logger.debug("Creating feed_items table if not exists")
        # Create a table to store feed item data (including full content).
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS feed_items (
                link TEXT PRIMARY KEY,
                title TEXT,
                published TEXT,
                summary TEXT,
                author TEXT,
                content TEXT
            )
        """)
        conn.commit()

        while True:
            logger.debug(f"Attempting to parse RSS feed from {url}")
            # Parse the RSS feed using feedparser.
            feed = feedparser.parse(url)
            _warn_if_unreadable(url, feed)

            logger.debug(f"Processing {len(feed.entries)} entries from feed")
            # Iterate over each entry in the feed.
            for entry in feed.entries:
                link = entry.get("link")
                if not link:
                    logger.debug("Skipping entry with no link")
                    continue

                # Check if we've already seen (and stored) this item.
                cursor.execute("SELECT link FROM feed_items WHERE link = ?", (link,))
                result = cursor.fetchone()

                # Only process if this item is new.
                if result is None:
                    logger.debug(f"Processing new entry with link: {link}")
                    # Extract fields from the feed entry.
                    title = entry.get("title", "")
                    published = entry.get("published", "")
                    summary = entry.get("summary", "")
                    author = entry.get("author", "")

                    # Attempt to get the "full content" from the 'content' field if it exists.
                    # Often this might be a list of dicts with 'value' being the HTML/text.
                    content = ""
                    if "content" in entry:
                        logger.debug("Extracting full content from entry")
                        content_list = entry["content"]
                        if isinstance(content_list, list) and len(content_list) > 0:
                            content = content_list[0].get("value", "")

                    # Prepare a dictionary to yield.
                    item_dict = {
                        "title": title,
                        "link": link,
                        "published": published,
                        "summary": summary,
                        "author": author,
                    }

                    logger.debug(f"Yielding new item: {title}")
                    # Yield the item so that the caller can process it.
                    yield item_dict

                    logger.debug("Storing new item in database")
                    # Store the new item in the database (INSERT).
                    cursor.execute(
                        """
                        INSERT INTO feed_items (link, title, published, summary, author, content)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """,
                        (link, title, published, summary, author, content),
                    )
                    conn.commit()

            if poll_interval_minutes == -1:
                # If poll_interval_minutes is -1, only poll once.
                break
            else:
                # Sleep for the specified poll interval (convert minutes to seconds).
                logger.debug(f"Sleeping for {poll_interval_minutes} minutes...")
                time.sleep(poll_interval_minutes * 60)
    finally:
        # Release the connection on every exit path, including a consumer
        # abandoning the generator (e.g. firstN) or an error mid-poll.
        conn.close()


@registry.register_source("rss")
@declare_category("input", title="Read a news feed", words="news headlines blog feed")
@declare_io(emits=RssItem)
@core.source(url=None)
def rss_source(
    url: Annotated[
        str,
        "The URL of the RSS feed to monitor. If None, reads from config using key 'RSS_URL'",
        ConfiguredBy(RSS_URL),
    ],
    db_path: Annotated[
        str, "Path to SQLite database file for storing entry history"
    ] = ":memory:",
    poll_interval_minutes: Annotated[
        int,
        "Number of minutes to wait between polling the RSS feed; -1 polls once "
        "and ends",
    ] = 10,
) -> Iterator[dict[str, Any]]:
    """
    Generator function that monitors and yields new entries from an RSS feed.

    This function continuously monitors an RSS feed at the specified URL and yields new entries
    as they become available. It uses a SQLite database to keep track of previously seen entries
    to avoid duplicates.

    Yields:
        dict: New entries from the RSS feed, containing feed item data.

    Example:
        >>> for entry in rss_source("http://example.com/feed.xml"):
        ...     print(entry["title"])
    """

    try:
        url = url or get_config().get(RSS_URL)
    except Exception as e:
        logger.error(f"Failed to get rss_url from config: {e}")
        raise

    yield from rss_monitor(url, db_path, poll_interval_minutes)
