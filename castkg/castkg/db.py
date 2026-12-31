"""Thin wrapper around the official Neo4j Python driver.

* read()  -> runs in a READ transaction (session.execute_read); used by all retrieval.
* write() -> runs in a WRITE transaction (session.execute_write); used by the loaders.
* schema()-> auto-commit transaction; schema commands (CREATE INDEX ...) cannot share
             a transaction with data writes.
Every call is parameterised: user text is passed as $parameters, never concatenated
into the query string (this prevents Cypher injection).
"""
from __future__ import annotations

import logging
from typing import Any

from .config import Settings

# Neo4j 5 sends "notifications" with query results, e.g. "the relationship type TAKEN_AT does
# not exist (yet)" when no photo has been uploaded. They are harmless hints for developers,
# so the driver is asked not to send them, and anything still logged is kept off the screen.
logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)


def _plain(value: Any) -> Any:
    """Convert driver types (Date, DateTime ...) to plain Python values for printing."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "iso_format"):
        return value.iso_format()
    return value


class Graph:
    def __init__(self, settings: Settings):
        from neo4j import GraphDatabase  # imported here so `--help` works without the driver

        self.settings = settings
        self.database = settings.neo4j_database
        self.driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password),
                                           notifications_min_severity="OFF")

    # -- context manager -------------------------------------------------------
    def __enter__(self) -> "Graph":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.driver.close()

    # -- queries -----------------------------------------------------------------
    def verify(self) -> str:
        self.driver.verify_connectivity()
        rows = self.read("CALL dbms.components() YIELD name, versions, edition "
                         "RETURN name, versions[0] AS version, edition")
        r = rows[0]
        return f"{r['name']} {r['version']} ({r['edition']})"

    def read(self, query: str, **params: Any) -> list[dict[str, Any]]:
        def work(tx):
            return [_plain(record.data()) for record in tx.run(query, params)]

        with self.driver.session(database=self.database) as session:
            return session.execute_read(work)

    def write(self, query: str, **params: Any) -> dict[str, int]:
        def work(tx):
            result = tx.run(query, params)
            counters = result.consume().counters
            names = ("nodes_created", "nodes_deleted", "relationships_created", "relationships_deleted",
                     "properties_set", "labels_added", "indexes_added", "constraints_added")
            return {k: getattr(counters, k, 0) for k in names if getattr(counters, k, 0)}

        with self.driver.session(database=self.database) as session:
            return session.execute_write(work)

    def write_rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        def work(tx):
            return [_plain(record.data()) for record in tx.run(query, params)]

        with self.driver.session(database=self.database) as session:
            return session.execute_write(work)

    def schema(self, query: str) -> None:
        with self.driver.session(database=self.database) as session:
            session.run(query).consume()
