"""Batched, read-only GitHub GraphQL for public Issue and IssueComment reactions."""
import json
import subprocess

QUERY = """
query PqcNoteReactions($ids: [ID!]!, $cursor: String) {
  nodes(ids: $ids) {
    id
    ... on Reactable {
      reactions(first: 100, after: $cursor) {
        nodes { content createdAt user { databaseId } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""
BATCH_SIZE = 100


def query(ids, cursor):
    data = {"query": QUERY, "variables": {"ids": ids, "cursor": cursor}}
    # IDs and cursors travel as JSON variables, never interpolated into a shell or query.
    result = subprocess.run(["gh", "api", "graphql", "--input", "-"],
                            input=json.dumps(data), encoding="utf-8", capture_output=True, check=True)
    return json.loads(result.stdout)


def read_reactions(period, request=query):
    """Yield (note URL, account ID, type, timestamp). Fail closed on incomplete pages."""
    notes = {n.node: n.url for m in period.learners.values() for n in m.notes if n.node}
    identifiers = sorted(notes)
    for start in range(0, len(identifiers), BATCH_SIZE):
        pending = [(identifiers[start:start + BATCH_SIZE], None)]
        visited = set()
        while pending:
            ids, cursor = pending.pop()
            payload = request(ids, cursor)
            if payload.get("errors"):
                raise RuntimeError("GitHub returned a partial reaction response. Retry this build.")
            nodes = payload["data"]["nodes"]
            if len(nodes) != len(ids) or not all(nodes) or {it["id"] for it in nodes} != set(ids):
                raise RuntimeError("A note changed during synchronization. Retry this build.")
            for item in nodes:
                connection = item["reactions"]
                key = item["id"]
                for reaction in connection["nodes"]:
                    uid = (reaction["user"] or {}).get("databaseId")
                    if uid:
                        yield notes[key], uid, reaction["content"], reaction["createdAt"]
                page = connection["pageInfo"]
                if page["hasNextPage"]:
                    after = page["endCursor"]
                    if not after or (key, after) in visited:
                        raise RuntimeError("GitHub did not advance the reaction cursor.")
                    visited.add((key, after))
                    pending.append(([key], after))
