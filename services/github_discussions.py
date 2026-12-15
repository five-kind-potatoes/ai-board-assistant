"""GitHub Discussions 가져오기 (9-5).

팀 Discussions의 글, 댓글, 답글을 GitHub GraphQL API로 읽어요. RAG 조각 만들기(services/rag.py)가 불러요.

- 저장소는 .env의 GITHUB_DISCUSSIONS_REPO("owner/name")예요. 조직 Discussions
  (github.com/orgs/<조직>/discussions)도 실제로는 조직의 저장소 하나에 들어 있어서, 그 저장소를 적어요.
- 토큰은 9-3과 같은 GITHUB_TOKEN이에요 (Discussions 읽기 권한이 필요해요).
- 에이전트가 고르는 일이 아니라 조각을 만드는 배치 작업이라 MCP를 거치지 않고 API를 직접 불러요.
- 작성자는 가져오지 않아요. GitHub 기록은 사람 정보 없이 다뤄요 (지켜야 할 원칙).
- GITHUB_DISCUSSIONS_SKIP(쉼표로 나눈 번호)에 적은 discussion은 가져오지 않아요.
  팀원 개인 기록(예: 지각 기록)처럼 AI 매니저가 다루지 않기로 한 글을 적어요.
"""
import logging
import os

import httpx

log = logging.getLogger(__name__)

GRAPHQL_URL = "https://api.github.com/graphql"
PAGE_SIZE = 25        # 한 번에 가져오는 discussion 수
COMMENTS_MAX = 100    # discussion 하나에서 가져오는 댓글 수 (넘으면 로그만 남겨요)
REPLIES_MAX = 50      # 댓글 하나에서 가져오는 답글 수

QUERY = """
query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    discussions(first: %d, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id number title url body createdAt updatedAt
        category { name }
        comments(first: %d) {
          totalCount
          nodes {
            id url body createdAt updatedAt isAnswer isMinimized
            replies(first: %d) {
              totalCount
              nodes { id url body createdAt updatedAt isMinimized }
            }
          }
        }
      }
    }
  }
}
""" % (PAGE_SIZE, COMMENTS_MAX, REPLIES_MAX)


class DiscussionsError(Exception):
    """Discussions를 읽지 못했을 때. 메시지는 reindex 결과에 그대로 보여 줘요."""


def discussions_repo():
    """.env의 GITHUB_DISCUSSIONS_REPO("owner/name") → (owner, name). 없거나 형식이 틀리면 None."""
    value = os.getenv("GITHUB_DISCUSSIONS_REPO", "").strip()
    owner, _, name = value.partition("/")
    return (owner, name) if owner and name and "/" not in name else None


def skipped_numbers():
    """.env의 GITHUB_DISCUSSIONS_SKIP("4, 12") → {4, 12}"""
    raw = os.getenv("GITHUB_DISCUSSIONS_SKIP", "")
    return {int(n) for n in raw.replace(" ", "").split(",") if n.isdigit()}


def _post(token, variables):
    try:
        res = httpx.post(GRAPHQL_URL, json={"query": QUERY, "variables": variables},
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
    except httpx.HTTPError as e:
        raise DiscussionsError(f"GitHub에 연결하지 못했어요: {e}") from e
    if res.status_code == 401:
        raise DiscussionsError("GITHUB_TOKEN이 맞지 않아요 (401).")
    if res.status_code != 200:
        raise DiscussionsError(f"GitHub API가 실패했어요 ({res.status_code}).")
    data = res.json()
    if data.get("errors"):
        raise DiscussionsError("GitHub API 오류: " + "; ".join(e.get("message", "") for e in data["errors"]))
    repo = (data.get("data") or {}).get("repository")
    if repo is None:
        raise DiscussionsError("저장소를 찾지 못했어요. GITHUB_DISCUSSIONS_REPO와 토큰 권한을 확인해 주세요.")
    return repo["discussions"]


def _comment(node, is_reply=False):
    return {
        "id": node["id"],
        "url": node["url"],
        "body": node.get("body") or "",
        "created_at": node["createdAt"],
        "updated_at": node["updatedAt"],
        "is_answer": bool(node.get("isAnswer")),
        "is_reply": is_reply,
    }


def _discussion(node):
    comments = []
    if node["comments"]["totalCount"] > COMMENTS_MAX:
        log.warning("discussion #%s의 댓글이 %d개를 넘어서 앞의 %d개만 가져와요.",
                    node["number"], COMMENTS_MAX, COMMENTS_MAX)
    for c in node["comments"]["nodes"]:
        if not c.get("isMinimized"):  # 숨긴 댓글(스팸, 지난 내용 등)은 빼요
            comments.append(_comment(c))
        comments += [_comment(r, is_reply=True) for r in c["replies"]["nodes"] if not r.get("isMinimized")]
    # 댓글이 달리거나 고쳐져도 바뀌게, discussion과 댓글 중 가장 늦은 시각을 버전으로 써요
    version = max([node["updatedAt"]] + [c["updated_at"] for c in comments])
    return {
        "id": node["id"],
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "body": node.get("body") or "",
        "category": (node.get("category") or {}).get("name", ""),
        "created_at": node["createdAt"],
        "version": f"{version}/{len(comments)}",
        "comments": comments,
    }


def fetch_all():
    """팀 Discussions를 모두 가져와요 (SKIP에 적은 번호는 빼고). 못 읽으면 DiscussionsError."""
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        raise DiscussionsError("GITHUB_TOKEN이 없어요.")
    repo = discussions_repo()
    if repo is None:
        raise DiscussionsError("GITHUB_DISCUSSIONS_REPO가 없거나 형식이 틀렸어요 (owner/name).")

    owner, name = repo
    skip = skipped_numbers()
    found, after = [], None
    while True:
        page = _post(token, {"owner": owner, "name": name, "after": after})
        found += [_discussion(n) for n in page["nodes"] if n["number"] not in skip]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        after = page["pageInfo"]["endCursor"]
