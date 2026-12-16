"""홈 그래프 AI 추천 연결(시험 적용): 저장된 본문 조각 벡터로 글끼리 내용 유사도를 계산한다.
Flask·DB를 모르며 결과를 저장하지 않는다. 연결 이유 설명이나 LLM 판단은 없다."""
import math

# 임시 기준값(글 5개 샘플): 데이터 30개 이후 재평가.
MIN_SCORE = 0.77


def post_vectors(rows):
    """(post_id, kind, 벡터) 목록 → 글별 본문(kind=body) 조각 벡터 평균. 댓글 조각은 쓰지 않는다."""
    grouped = {}
    for post_id, kind, vector in rows:
        if kind == "body":
            grouped.setdefault(post_id, []).append([float(x) for x in vector])
    return {pid: [sum(col) / len(vs) for col in zip(*vs)] for pid, vs in grouped.items()}


def _unit(vector):
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else None


def recommend_links(post_ids, vectors, min_score=MIN_SCORE):
    """기준 이상인 모든 글 쌍을 한 번씩 잇는다.

    post_ids에 있고 벡터가 있는 글만 쓴다. 점수 높은 순 [{source, target, score}].
    shortcut: 모든 쌍 비교(n²), 글이 수천 개로 늘면 근접 이웃 검색으로 바꾼다.
    """
    units = [(pid, u) for pid in dict.fromkeys(post_ids) if pid in vectors and (u := _unit(vectors[pid]))]
    links = []
    for i, (a, ua) in enumerate(units):
        for b, ub in units[i + 1:]:
            if (score := sum(x * y for x, y in zip(ua, ub))) >= min_score:
                links.append((a, b, score))
    return [{"source": a, "target": b, "score": round(s, 4)}
            for a, b, s in sorted(links, key=lambda link: -link[2])]


def post_links(post_id, post_ids, vectors, min_score=MIN_SCORE):
    """recommend_links에서 post_id가 낀 간선만: 그 글과 나머지 글 쌍(n-1)만 계산한다. 점수 높은 순 [{post_id, score}].

    post_id가 post_ids에 없거나 벡터가 없으면 [].
    """
    ids = list(dict.fromkeys(post_ids))
    if post_id not in ids or post_id not in vectors or not (u := _unit(vectors[post_id])):
        return []
    links = []
    for other in ids:
        if other != post_id and other in vectors and (uo := _unit(vectors[other])):
            if (score := sum(x * y for x, y in zip(u, uo))) >= min_score:
                links.append((other, score))
    return [{"post_id": other, "score": round(s, 4)} for other, s in sorted(links, key=lambda link: -link[1])]
