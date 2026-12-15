"""개발용 샘플 데이터 (RAG·에이전트를 확인하려고 넣는 가짜 기록).

  flask sample-data          샘플을 넣고 RAG 조각을 다시 만들어요
  flask sample-data --clear  샘플만 지우고 RAG 조각을 다시 만들어요

- 샘플 문서에는 모두 sample: True가 붙어 있어서, 실제 기록은 남기고 샘플만 지울 수 있어요.
- 개발용 도구라서 repositories/를 거치지 않고 DB에 바로 써요 (작성 시간을 과거로 넣어야 해서).
- 팀원은 이름으로 찾아요. 없는 이름의 기록은 건너뛰어요.
- 스프린트는 11/30~12/11 사이 3개예요. 기간이 겹치는 스프린트가 이미 있으면 넣지 않아요.
- 결정이 바뀐 기록(PR 승인 2명 → 1명, API 명세 Notion → Swagger)을 일부러 넣어 뒀어요.
- 회고 글은 31개이고 모두 태그가 있어요. 중복 점검(9-2)을 확인하려고 비슷한 주제의 글(JWT, 리뷰 규칙, 배포)을 몇 개 넣었어요.
"""
from datetime import datetime

from db import get_db

SAMPLE_COLLECTIONS = ["sprints", "posts", "comments", "core_times"]


def _at(day, hour=21, minute=0):
    """'12-04' → 그날 그 시각 (이 컴퓨터 시간대). 월이 11이면 2026년 11월이에요."""
    month, d = (int(x) for x in day.split("-"))
    return datetime(2026, month, d, hour, minute).astimezone()


# ---------- 스프린트 ----------

SPRINTS = [
    {
        "key": "S1", "goal": "기획과 설계: 요구사항, ERD, API 명세",
        "start_date": "2026-11-30", "end_date": "2026-12-03",
        "roles": {"Hailey": "PM·프론트엔드", "Lee": "백엔드(DB)", "Brian": "백엔드(인증)",
                  "Jay": "프론트엔드", "Ron": "프론트엔드·인프라"},
        "keep": ["첫날 범위를 상품 목록·장바구니·주문으로 좁혀서 집중할 수 있었다",
                 "ERD를 다 같이 그려서 모두가 데이터 구조를 이해했다"],
        "problem": ["스크럼이 40분까지 길어졌다",
                    "API 응답 필드 이름 표기가 사람마다 달랐다"],
        "tries": [("스크럼은 15분 타이머를 켜고 하기", True),
                  ("응답 JSON 필드는 camelCase로 통일하기", True)],
    },
    {
        "key": "S2", "goal": "회원가입·로그인과 상품 목록",
        "start_date": "2026-12-04", "end_date": "2026-12-07",
        "roles": {"Hailey": "상품 목록 화면", "Lee": "상품 API", "Brian": "로그인 API",
                  "Jay": "회원가입 화면", "Ron": "토큰 처리(프론트)"},
        "keep": ["로그인 방식을 코어타임에 충분히 토론하고 정했다",
                 "토큰 흐름을 Brian과 Ron이 페어로 구현해서 금방 맞췄다"],
        "problem": ["PR 리뷰 대기가 길어서 작업이 반나절씩 멈췄다",
                    "상품 검색 기능을 끝내지 못했다"],
        "tries": [("PR은 하루 안에 리뷰하기", True),
                  ("코어타임 첫 30분은 리뷰 시간으로 쓰기", True),
                  ("큰 PR은 300줄 이하로 쪼개기", False)],
    },
    {
        "key": "S3", "goal": "장바구니·주문과 첫 배포",
        "start_date": "2026-12-08", "end_date": "2026-12-11",
        "roles": {"Hailey": "장바구니 화면", "Lee": "주문 API", "Brian": "배포(EC2·GitHub Actions)",
                  "Jay": "주문 화면", "Ron": "모의 결제"},
        "keep": ["리뷰 규칙을 바꾼 뒤 리뷰가 확실히 빨라졌다",
                 "배포 체크리스트 덕분에 두 번째 배포는 10분 만에 끝났다"],
        "problem": ["Notion API 명세가 실제 코드와 달라졌다",
                    "장바구니 수량 버그를 배포한 뒤에야 발견했다"],
        "tries": [("API 명세는 Swagger로 자동 생성하기", None),
                  ("배포 전에 주요 흐름 수동 테스트 체크리스트 돌리기", None),
                  ("큰 PR은 300줄 이하로 쪼개기", None)],
    },
]


# ---------- 개인 회고 글과 댓글 ----------

POSTS = [
    {
        "author": "Hailey", "sprint": "S1", "at": _at("11-30"),
        "title": "첫날 회고: 범위를 줄이는 게 제일 어려웠다",
        "tags": ["기획", "회의"],
        "content": "차세대 쿠팡이라는 주제를 정하고 나니 하고 싶은 게 너무 많았다. 추천, 리뷰, 실시간 배송 조회, 쿠폰까지 "
                   "다 나왔는데 발표까지 4주밖에 없다.\n"
                   "코어타임에 필수 기능과 나중 기능을 나눴다. 필수는 상품 목록, 장바구니, 주문. 추천과 리뷰는 시간이 남으면 하기로 했다.\n"
                   "욕심을 내려놓는 게 생각보다 어려웠지만, 정하고 나니 다들 표정이 편해졌다.",
        "comments": [("Lee", "범위 줄인 거 진짜 잘한 것 같아요. 추천은 S4 이후에 다시 이야기해요!"),
                     ("Jay", "필수 기능 목록 노션에 정리해 둘게요")],
    },
    {
        "author": "Lee", "sprint": "S1", "at": _at("12-01", 22),
        "title": "ERD 그리면서 배운 것",
        "tags": ["설계", "DB"],
        "content": "오늘 코어타임에 다 같이 ERD를 그렸다. DB는 MongoDB를 쓰기로 했는데, 관계형 DB에 익숙해서 처음엔 컬렉션을 어떻게 "
                   "나눌지 감이 안 왔다.\n"
                   "상품(products) 컬렉션에는 이름, 가격, 재고, 이미지 주소, 카테고리를 넣는다. 카테고리는 하나의 상품이 여러 카테고리에 "
                   "속할 수 있어서 배열로 저장하기로 했다. 예를 들면 '생수'는 '식품'과 '생활용품' 둘 다에 들어간다.\n"
                   "가장 오래 이야기한 건 장바구니였다. 사용자 문서 안에 장바구니를 배열로 넣자는 의견과 따로 carts 컬렉션을 두자는 "
                   "의견이 있었는데, 장바구니는 자주 바뀌고 사용자 정보는 거의 안 바뀌니까 따로 두는 게 낫다는 결론이 났다.\n"
                   "주문(orders)에는 주문할 때의 상품 이름과 가격을 복사해서 저장한다. 나중에 상품 가격이 바뀌어도 주문 내역은 그대로 "
                   "남아야 하기 때문이다. 이걸 스냅샷이라고 부른다는 걸 처음 알았다.\n"
                   "Brian이 인증 쪽 필드를 정리해 줬고, Ron은 이미지 저장을 S3로 하자고 제안했다. 이미지 파일을 DB에 넣지 않고 주소만 "
                   "저장하기로 했다.\n"
                   "다 같이 그리니까 시간은 오래 걸렸지만, 각자 맡은 부분이 다른 사람 부분과 어떻게 연결되는지 다들 알게 된 것 같다.",
        "comments": [("Brian", "스냅샷 이야기 정리해 줘서 고마워요. 주문 API 만들 때 참고할게요"),
                     ("Ron", "S3 버킷은 제가 만들어 둘게요")],
    },
    {
        "author": "Brian", "sprint": "S1", "at": _at("12-02"),
        "title": "API 명세 처음 써 봤다",
        "tags": ["API", "문서화"],
        "content": "API 명세를 Notion에 정리하기 시작했다. 막상 써 보니 같은 걸 부르는 이름이 사람마다 달랐다. 나는 product_id, "
                   "Jay는 productId라고 쓰고 있었다.\n"
                   "코어타임에 이야기해서 응답 JSON 필드는 camelCase로 통일하기로 했다. 프론트에서 바로 쓰기 편하다는 이유였다. "
                   "DB 필드는 snake_case로 두고 응답할 때만 바꾼다.\n"
                   "명세를 먼저 맞추니 프론트와 백엔드가 동시에 작업할 수 있어서 좋았다.",
        "comments": [("Jay", "camelCase로 정해져서 다행이에요 ㅎㅎ"),
                     ("Hailey", "명세 링크 README에도 걸어 두면 좋을 것 같아요")],
    },
    {
        "author": "Jay", "sprint": "S1", "at": _at("12-03", 20),
        "title": "스크럼이 너무 길었다",
        "tags": ["회의", "협업"],
        "content": "오늘 스크럼이 40분 걸렸다. 어제 한 일, 오늘 할 일만 말하면 되는데 중간에 설계 이야기로 빠졌다.\n"
                   "끝나고 나니 오전이 거의 지나 있었다. 다음 스프린트부터는 15분 타이머를 켜고, 긴 이야기는 코어타임으로 넘기자고 "
                   "회고에 적었다.",
        "comments": [("Ron", "타이머 제가 켤게요! 15분 지나면 알람 울리게")],
    },
    {
        "author": "Ron", "sprint": "S1", "at": _at("12-03", 22),
        "title": "브랜치 전략과 PR 규칙 정리",
        "tags": ["Git", "코드리뷰", "협업"],
        "content": "브랜치 전략은 GitHub Flow로 정했다. main에서 기능 브랜치를 따고, PR로 합친다. main에는 직접 push하지 못하게 "
                   "보호 규칙을 걸었다.\n"
                   "PR은 2명이 승인해야 합칠 수 있게 했다. 다 같이 코드를 보자는 의미였다.\n"
                   "커밋 메시지는 feat:, fix:, docs:, refactor:로 시작하기로 했다.",
        "comments": [("Lee", "2명 승인은 좀 빡빡할 수도 있겠지만 일단 해 봐요")],
    },
    {
        "author": "Brian", "sprint": "S2", "at": _at("12-04", 23),
        "title": "로그인 방식, JWT로 정했다",
        "tags": ["인증", "백엔드", "회의"],
        "content": "오늘 코어타임 주제는 로그인 방식이었다. 세션 방식과 JWT 중에 무엇을 쓸지 한 시간 가까이 이야기했다.\n"
                   "세션 방식은 서버가 로그인 상태를 기억하니 로그아웃 처리가 쉽고 익숙하다. 하지만 우리는 프론트엔드와 백엔드를 따로 "
                   "배포하고, 나중에 서버를 여러 대로 늘릴 수도 있어서 서버가 상태를 들고 있는 게 부담이 된다.\n"
                   "그래서 JWT로 정했다. access token은 30분, refresh token은 7일로 했다. access token은 프론트 메모리에 두고, "
                   "refresh token은 httpOnly 쿠키에 넣어서 자바스크립트로 꺼낼 수 없게 한다. access token이 만료되면 refresh token으로 "
                   "새로 받는다.\n"
                   "로그아웃하면 refresh token을 DB의 블랙리스트에 넣어서 다시 쓰지 못하게 하기로 했다. JWT의 단점인 '발급한 토큰을 "
                   "취소하기 어렵다'를 이렇게 보완한다.\n"
                   "비밀번호는 bcrypt로 해시해서 저장한다. 회원가입 화면은 Jay가, 프론트 토큰 처리는 Ron이 맡았다.\n"
                   "토론이 길었지만 각자 걱정하던 점을 다 꺼내 놓고 정해서 그런지 결정에 다들 납득한 분위기였다.",
        "comments": [("Ron", "refresh 흐름 내일 같이 페어로 해요!"),
                     ("Hailey", "정리 최고예요. 이 글 링크를 API 명세 로그인 부분에 걸어 둘게요"),
                     ("Lee", "블랙리스트 컬렉션은 TTL 인덱스로 7일 뒤 자동으로 지워지게 하면 좋을 것 같아요")],
    },
    {
        "author": "Hailey", "sprint": "S2", "at": _at("12-05"),
        "title": "상품 목록 페이지네이션",
        "tags": ["프론트엔드", "API"],
        "content": "상품 목록을 무한 스크롤로 할지 페이지 번호로 할지 고민했다. 무한 스크롤이 요즘 느낌이지만, 뒤로 가기를 하면 "
                   "보던 위치를 잃어버리는 문제가 있다.\n"
                   "코어타임에서 페이지 번호 방식으로 정했다. 한 페이지에 20개씩, 정렬은 최신순·가격 낮은순·가격 높은순 세 가지.\n"
                   "Lee가 API에서 page와 sort를 받아 주기로 했다.",
        "comments": [("Lee", "page, size, sort 파라미터로 만들어 둘게요")],
    },
    {
        "author": "Jay", "sprint": "S2", "at": _at("12-06", 19),
        "title": "리뷰를 기다리다 하루가 갔다",
        "tags": ["코드리뷰", "협업"],
        "content": "회원가입 화면 PR을 올렸는데 2명 승인이 필요해서 오후 내내 기다렸다. 그사이 다음 작업을 시작했다가 충돌이 나서 "
                   "다시 고쳤다.\n"
                   "다들 자기 작업이 바쁜 건 알지만, 리뷰가 늦어지니 흐름이 끊긴다. 회고 때 리뷰 규칙을 다시 이야기해 보고 싶다.",
        "comments": [("Brian", "미안해요ㅠ 저도 알림을 놓쳤어요. 리뷰 시간을 따로 정하면 좋겠어요"),
                     ("Hailey", "회고 안건으로 올려 둘게요")],
    },
    {
        "author": "Ron", "sprint": "S2", "at": _at("12-07", 18),
        "title": "프론트에서 토큰 다루기",
        "tags": ["인증", "프론트엔드", "페어프로그래밍"],
        "content": "Brian이랑 페어로 토큰 흐름을 붙였다. fetch를 감싸는 함수를 하나 만들어서, 응답이 401이면 refresh 요청을 보내고 "
                   "새 access token으로 원래 요청을 다시 보내게 했다.\n"
                   "refresh 요청이 동시에 여러 번 나가는 문제가 있어서, 진행 중인 refresh가 있으면 그걸 기다리게 고쳤다.\n"
                   "페어로 하니까 백엔드 쪽 사정을 바로 물어볼 수 있어서 금방 끝났다.",
        "comments": [],
    },
    {
        "author": "Lee", "sprint": "S2", "at": _at("12-07", 22),
        "title": "S2 마무리하며",
        "tags": ["회고", "코드리뷰"],
        "content": "로그인과 회원가입, 상품 목록이 끝났다. 상품 검색은 시간이 모자라서 다음 스프린트 이후로 미뤘다.\n"
                   "이번 스프린트에서 가장 아쉬웠던 건 리뷰 대기였다. 회고에서 PR은 하루 안에 리뷰하고, 코어타임 첫 30분을 리뷰 시간으로 "
                   "쓰기로 했다.",
        "comments": [("Jay", "리뷰 시간 생겨서 좋아요!")],
    },
    {
        "author": "Hailey", "sprint": "S3", "at": _at("12-08", 20),
        "title": "PR 리뷰 규칙을 바꿨다",
        "tags": ["코드리뷰", "협업", "회의"],
        "content": "S2 회고에서 나온 리뷰 대기 문제를 코어타임에서 다시 이야기했다.\n"
                   "PR 승인을 2명에서 1명으로 줄였다. 대신 PR을 올리면 하루 안에 누군가 꼭 리뷰하고, 코어타임 첫 30분은 다 같이 리뷰만 한다.\n"
                   "큰 PR은 리뷰하기 힘드니 300줄 이하로 쪼개 보자는 이야기도 나왔다.",
        "comments": [("Ron", "1명 승인 + 리뷰 시간 조합 좋네요"),
                     ("Brian", "300줄은 지키기 어려울 것 같은데 노력해 볼게요")],
    },
    {
        "author": "Ron", "sprint": "S3", "at": _at("12-09", 21),
        "title": "결제는 모의 결제로",
        "tags": ["결제", "백엔드"],
        "content": "실제 PG사 결제를 붙이려면 사업자 정보와 심사가 필요해서, 이번 프로젝트에서는 모의 결제로 하기로 했다.\n"
                   "결제 버튼을 누르면 1초 뒤에 성공 응답을 주고, 카드 번호가 0000으로 시작하면 실패하게 했다.\n"
                   "주문 상태는 결제대기 → 결제완료 → 배송중 → 배송완료 네 단계로 정했다.",
        "comments": [("Lee", "주문 API에서 상태 바꾸는 부분 맞춰 둘게요")],
    },
    {
        "author": "Brian", "sprint": "S3", "at": _at("12-10", 23, 30),
        "title": "첫 배포 삽질기",
        "tags": ["배포", "인프라"],
        "content": "드디어 첫 배포를 했다. AWS EC2에 서버를 올리고, GitHub Actions로 main에 합쳐지면 자동으로 배포되게 했다.\n"
                   "처음 두 시간은 환경 변수 때문에 날렸다. 로컬에서는 .env를 읽는데, 서버에는 .env가 없어서 DB 주소가 비어 있었다. "
                   "GitHub Secrets에 값을 넣고 배포할 때 환경 변수로 넘기게 고쳤다.\n"
                   "그다음엔 이미지가 안 보였다. S3 버킷 권한이 비공개로 되어 있었다. Ron이 버킷 정책을 고쳐 줬다.\n"
                   "마지막으로 프론트에서 API를 부르면 CORS 오류가 났다. 백엔드에서 프론트 주소만 허용하게 설정했다.\n"
                   "배포하고 나서 팀 규칙 두 가지를 정했다. 첫째, 금요일 오후에는 배포하지 않는다. 문제가 생기면 주말에 고치기 어렵다. "
                   "둘째, 배포 전에 체크리스트를 확인한다. 환경 변수, DB 연결, 이미지, 로그인, 주문 흐름.\n"
                   "덕분에 두 번째 배포는 10분 만에 끝났다. 처음 배포한 서비스 주소를 팀 채팅에 올렸을 때 다들 신기해했다.",
        "comments": [("Hailey", "고생 많았어요!! 체크리스트 README에 넣어 둘게요"),
                     ("Jay", "주소 들어가 봤는데 진짜 돌아가서 감동..."),
                     ("Ron", "버킷 정책은 읽기만 공개로 해 뒀어요")],
    },
    {
        "author": "Jay", "sprint": "S3", "at": _at("12-11", 19),
        "title": "이번엔 리뷰가 빨랐다",
        "tags": ["코드리뷰", "테스트", "버그"],
        "content": "리뷰 규칙을 바꾸고 나서 PR이 하루를 넘긴 적이 없다. 코어타임 첫 30분 리뷰 시간이 특히 좋았다.\n"
                   "아쉬운 건 장바구니 수량 버그였다. 수량을 0으로 바꾸면 상품이 지워져야 하는데 0개짜리가 남아 있었다. 배포하고 나서야 "
                   "알았다. 배포 전에 주요 흐름을 직접 눌러 보는 체크리스트가 필요하다.",
        "comments": [("Hailey", "수량 버그 제가 고쳤어요. 테스트 체크리스트 같이 만들어요")],
    },
    {
        "author": "Lee", "sprint": "S3", "at": _at("12-11", 22),
        "title": "API 명세를 Swagger로 옮기자",
        "tags": ["API", "문서화"],
        "content": "Notion에 쓴 API 명세가 실제 코드와 점점 달라지고 있다. 코드를 고치고 명세 고치는 걸 자꾸 잊는다.\n"
                   "그래서 S3 회고에서 API 명세를 Swagger로 옮기기로 했다. 코드에서 명세를 자동으로 만들면 둘이 어긋날 일이 없다.\n"
                   "Notion 명세는 Swagger로 다 옮기면 지우기로 했다.",
        "comments": [("Brian", "Swagger 설정은 제가 해 볼게요")],
    },    # ---- 9-2에서 더한 글 (게시판 tool과 중복 점검을 확인하려고, 기존 글과 비슷한 주제도 일부러 넣었어요) ----
    {
        "author": "Ron", "sprint": "S1", "at": _at("12-01", 18),
        "title": "개발 환경 맞추기",
        "tags": ["인프라", "문서화"],
        "content": "첫 주에 생각보다 시간이 많이 든 건 개발 환경이었다. 누구는 Node 18, 누구는 Node 20을 쓰고 있어서 같은 코드가 "
                   "어떤 사람한테서만 안 돌아갔다.\n"
                   ".nvmrc로 버전을 고정하고, .env.example을 만들어서 어떤 환경 변수가 필요한지 적어 뒀다. README에는 처음 받아서 "
                   "실행하기까지의 순서를 적었다. 새로 합류하는 사람이 있어도 30분 안에 띄울 수 있게 하는 게 목표다.",
        "comments": [("Jay", "README 순서대로 하니까 한 번에 됐어요!")],
    },
    {
        "author": "Jay", "sprint": "S1", "at": _at("12-02", 17),
        "title": "와이어프레임 그려 보기",
        "tags": ["기획", "프론트엔드"],
        "content": "Figma로 화면 다섯 개의 와이어프레임을 그렸다. 상품 목록, 상품 상세, 장바구니, 주문, 마이페이지.\n"
                   "그려 놓고 보니 API 명세에 빠진 게 보였다. 장바구니 화면에 상품 이미지가 필요한데 장바구니 API는 상품 id만 주고 있었다. "
                   "화면을 먼저 그려 보는 게 명세를 점검하는 데도 도움이 된다는 걸 알았다.",
        "comments": [("Lee", "장바구니 API에 이름, 가격, 이미지도 같이 넣을게요")],
    },
    {
        "author": "Hailey", "sprint": "S1", "at": _at("12-03", 11),
        "title": "역할 나누기 고민",
        "tags": ["협업", "기획"],
        "content": "역할을 나눌 때 잘하는 걸 맡을지, 해 보고 싶은 걸 맡을지 이야기를 나눴다. 잘하는 것만 하면 빠르지만 배우는 게 적다.\n"
                   "그래서 스프린트마다 역할을 조금씩 바꾸기로 했다. 대신 처음 맡는 사람 옆에는 해 본 사람이 페어로 붙는다.\n"
                   "역할표는 스프린트 시작할 때마다 감자밭에 적는다.",
        "comments": [("Brian", "저는 S3에 인프라를 해 보고 싶어요"), ("Ron", "그럼 제가 옆에서 도와줄게요")],
    },
    {
        "author": "Lee", "sprint": "S2", "at": _at("12-04", 20),
        "title": "상품 API와 MongoDB 인덱스",
        "tags": ["DB", "API", "성능"],
        "content": "상품 목록 API를 만들고 샘플 상품 1만 개를 넣어 봤더니 카테고리로 거를 때 응답이 1초 가까이 걸렸다.\n"
                   "explain()으로 보니 컬렉션 전체를 읽고 있었다. categories와 price에 인덱스를 걸었더니 30ms로 줄었다.\n"
                   "정렬에 쓰는 필드도 인덱스에 같이 넣어야 한다는 걸 배웠다.",
        "comments": [("Hailey", "목록 화면에서 체감될 만큼 빨라졌어요")],
    },
    {
        "author": "Jay", "sprint": "S2", "at": _at("12-05", 21),
        "title": "회원가입 폼 검증",
        "tags": ["프론트엔드", "인증"],
        "content": "회원가입 화면에서 이메일 형식과 비밀번호 규칙(8자 이상, 숫자 포함)을 검사하게 했다.\n"
                   "처음엔 프론트에서만 검사했는데, Brian이 API를 직접 부르면 검사를 건너뛸 수 있다고 알려 줬다. "
                   "그래서 같은 규칙을 백엔드에서도 검사하고, 프론트 검사는 사용자에게 빨리 알려 주는 용도로만 쓰기로 했다.",
        "comments": [("Brian", "에러 메시지는 백엔드랑 같은 문구로 맞춰요")],
    },
    {
        "author": "Brian", "sprint": "S2", "at": _at("12-05", 23),
        "title": "refresh token은 왜 쿠키에 넣을까",
        "tags": ["인증", "백엔드"],
        "content": "JWT로 정하고 나서 refresh token을 어디에 둘지 다시 찾아봤다. localStorage에 두면 자바스크립트로 꺼낼 수 있어서, "
                   "XSS 공격을 당하면 토큰을 그대로 뺏긴다.\n"
                   "httpOnly 쿠키에 넣으면 자바스크립트로는 읽을 수 없다. 대신 CSRF를 막으려고 SameSite=Strict를 걸었다.\n"
                   "access token은 30분으로 짧게 두고 메모리에만 들고 있으니, 새로고침하면 refresh token으로 다시 받는다.",
        "comments": [("Ron", "프론트에서 새로고침할 때 refresh 먼저 부르게 해 뒀어요")],
    },
    {
        "author": "Hailey", "sprint": "S2", "at": _at("12-06", 15),
        "title": "Git 충돌을 처음 크게 겪었다",
        "tags": ["Git", "협업"],
        "content": "상품 목록 화면 브랜치를 사흘 동안 붙잡고 있다가 main에 합치려니 충돌이 20군데 났다. 공통 레이아웃 파일을 "
                   "Jay도 고치고 있었다.\n"
                   "Jay랑 화면을 같이 보면서 하나씩 풀었다. 다음부터는 main을 매일 아침 받아서 합치고, PR은 작게 자주 올리기로 했다.",
        "comments": [("Jay", "레이아웃 파일 고칠 땐 채팅에 먼저 말할게요")],
    },
    {
        "author": "Ron", "sprint": "S2", "at": _at("12-06", 22),
        "title": "막혔을 때 도와 달라고 말하기",
        "tags": ["회고", "협업"],
        "content": "오늘은 토큰 재발급 버그를 오후 내내 혼자 붙잡고 있었다. 저녁에야 Brian에게 물어봤는데 10분 만에 풀렸다.\n"
                   "혼자 해결해야 한다는 생각에 말을 못 꺼냈던 것 같다. 30분 넘게 막히면 팀 채팅에 올리기로 스스로 정했다.",
        "comments": [("Brian", "언제든 물어봐요! 저도 막히면 바로 물어볼게요"), ("Hailey", "30분 규칙 팀 규칙으로 해도 좋겠어요")],
    },
    {
        "author": "Lee", "sprint": "S2", "at": _at("12-07", 16),
        "title": "에러 응답 형식 통일",
        "tags": ["API", "백엔드"],
        "content": "API마다 에러 응답 모양이 달랐다. 어떤 건 문자열만, 어떤 건 {message}, 어떤 건 {error}.\n"
                   "{\"error\": {\"code\": \"OUT_OF_STOCK\", \"message\": \"재고가 부족해요\"}} 형식으로 통일하고, HTTP 상태 코드도 "
                   "400(입력 오류), 401(로그인 필요), 404(없음), 409(충돌)로 맞췄다. 프론트는 code로 분기하고 message는 그대로 보여 준다.",
        "comments": [("Jay", "프론트에서 에러 처리 함수 하나로 합쳤어요")],
    },
    {
        "author": "Jay", "sprint": "S3", "at": _at("12-08", 22),
        "title": "리뷰 승인 1명으로 바꾼 첫날",
        "tags": ["코드리뷰", "협업"],
        "content": "오늘부터 PR 승인이 1명으로 줄었다. 아침에 올린 PR이 점심 전에 합쳐졌다. 기다리는 동안 다른 작업을 벌이지 않아도 되니 "
                   "흐름이 덜 끊긴다.\n"
                   "코어타임 첫 30분 리뷰 시간에 다 같이 화면을 보며 PR 두 개를 봤다. 다른 사람 코드를 읽으니 전체 구조가 더 잘 보였다.",
        "comments": [("Hailey", "리뷰 시간 계속 지켜 봐요!")],
    },
    {
        "author": "Lee", "sprint": "S3", "at": _at("12-09", 23),
        "title": "주문할 때 재고 줄이기",
        "tags": ["DB", "백엔드", "버그"],
        "content": "두 사람이 마지막 남은 상품을 동시에 주문하면 재고가 -1이 되는 버그가 있었다. 재고를 읽고, 확인하고, 줄이는 사이에 "
                   "다른 요청이 끼어들었다.\n"
                   "findOneAndUpdate에 '재고가 주문 수량 이상일 때만'이라는 조건을 넣어서, 확인과 감소를 한 번에 하게 고쳤다. "
                   "조건에 안 맞으면 OUT_OF_STOCK 에러를 돌려준다.",
        "comments": [("Brian", "동시 요청 테스트 스크립트 저도 써 볼게요")],
    },
    {
        "author": "Hailey", "sprint": "S3", "at": _at("12-09", 16),
        "title": "장바구니 상태는 어디에 둘까",
        "tags": ["프론트엔드"],
        "content": "로그인 전에도 장바구니에 담을 수 있어야 해서, 처음엔 localStorage에 두고 로그인하면 서버 장바구니로 옮기기로 했다.\n"
                   "로그인할 때 두 장바구니를 합치는 규칙이 필요했다. 같은 상품이면 수량을 더하고, 재고보다 많으면 재고만큼만 담는다.",
        "comments": [("Lee", "합치는 API 만들어 둘게요")],
    },
    {
        "author": "Brian", "sprint": "S3", "at": _at("12-10", 14),
        "title": "GitHub Actions로 자동 배포 만들기",
        "tags": ["배포", "인프라", "Git"],
        "content": "main에 합쳐지면 GitHub Actions가 테스트를 돌리고, 통과하면 EC2에 접속해서 새 코드를 받고 서버를 다시 켜게 했다.\n"
                   "서버 주소와 SSH 키, DB 주소는 GitHub Secrets에 넣었다. 처음엔 Secrets 이름을 잘못 써서 빈 값이 넘어갔다.\n"
                   "이제 배포가 사람 손을 거치지 않아서, 금요일 오후에는 main에 합치지 않기로 했다.",
        "comments": [("Ron", "배포 알림을 팀 채팅으로 오게 해 둘게요")],
    },
    {
        "author": "Ron", "sprint": "S3", "at": _at("12-10", 17),
        "title": "상품 이미지를 S3로 올리기",
        "tags": ["인프라", "백엔드"],
        "content": "상품 이미지를 서버를 거치지 않고 브라우저에서 S3로 바로 올리게 했다. 서버는 presigned URL만 만들어 준다.\n"
                   "이미지가 서버를 거치지 않으니 서버 부담이 줄었다. URL은 5분 뒤에 만료된다.",
        "comments": [],
    },
    {
        "author": "Jay", "sprint": "S3", "at": _at("12-11", 13),
        "title": "수동 테스트 체크리스트 만들기",
        "tags": ["테스트", "배포"],
        "content": "장바구니 수량 버그를 배포한 뒤에 발견해서, 배포 전에 손으로 눌러 볼 체크리스트를 만들었다.\n"
                   "회원가입 → 로그인 → 상품 검색 → 장바구니 담기 → 수량 0으로 바꾸기 → 주문 → 모의 결제 실패 → 결제 성공. "
                   "10분이면 다 돌 수 있다. README에 넣고 배포 PR에 체크했는지 적기로 했다.",
        "comments": [("Hailey", "자동 테스트로 옮길 것도 표시해 두면 좋겠어요")],
    },
    {
        "author": "Hailey", "sprint": "S3", "at": _at("12-11", 23),
        "title": "S3를 마치며: 리뷰는 빨라졌는데 문서가 밀렸다",
        "tags": ["회고", "문서화"],
        "content": "S3에서 장바구니, 주문, 첫 배포까지 끝냈다. 리뷰 규칙을 바꾼 뒤 PR이 하루를 넘기지 않았다.\n"
                   "대신 문서가 밀렸다. API 명세는 코드와 어긋났고, README의 실행 방법도 예전 그대로였다. 다음 스프린트에서는 "
                   "Swagger로 명세를 옮기고, PR에 문서도 같이 고쳤는지 체크하기로 했다.",
        "comments": [("Lee", "Swagger는 제가 먼저 해 볼게요")],
    },
]



# ---------- 코어타임 ----------

CORE_TIMES = [
    ("2026-11-30", "14:00", "프로젝트 범위 정하기", "필수: 상품 목록, 장바구니, 주문\n나중에: 추천, 리뷰, 쿠폰", "Hailey"),
    ("2026-12-01", "15:00", "ERD 같이 그리기", "DB는 MongoDB. 장바구니는 carts 컬렉션으로 분리, 주문에는 상품 스냅샷 저장", "Lee"),
    ("2026-12-02", "14:00", "API 명세 맞추기", "응답 JSON 필드는 camelCase로 통일. 명세는 Notion에 정리", "Brian"),
    ("2026-12-03", "16:00", "브랜치 전략과 PR 규칙", "GitHub Flow, main 보호, PR 승인 2명, 커밋 컨벤션 feat/fix/docs/refactor", "Ron"),
    ("2026-12-04", "14:00", "로그인 방식 정하기", "세션 vs JWT → JWT로 결정\naccess 30분, refresh 7일(httpOnly 쿠키), 비밀번호는 bcrypt", "Brian"),
    ("2026-12-05", "13:30", "상품 목록 화면 리뷰", "페이지당 20개, 무한 스크롤 대신 페이지 번호. 정렬 3가지", "Hailey"),
    ("2026-12-07", "17:00", "S2 회고", "상품 검색은 다음 스프린트 이후로 미룸", "Lee"),
    ("2026-12-08", "14:00", "PR 리뷰 규칙 다시 정하기", "승인 2명 → 1명. 하루 안에 리뷰, 코어타임 첫 30분은 리뷰 시간", "Hailey"),
    ("2026-12-09", "14:30", "주문·결제 흐름", "실제 PG 대신 모의 결제\n주문 상태: 결제대기 → 결제완료 → 배송중 → 배송완료", "Ron"),
    ("2026-12-10", "20:00", "첫 배포", "EC2 + GitHub Actions 자동 배포. 금요일 오후 배포 금지, 배포 전 체크리스트 확인", "Brian"),
    ("2026-12-11", "15:00", "S3 회고와 다음 스프린트 준비", "API 명세는 Swagger로 옮기기, 배포 전 수동 테스트 체크리스트 만들기", "Jay"),
]


# ---------- 넣기 / 지우기 ----------

class SampleDataError(Exception):
    """샘플을 넣을 수 없을 때 (이미 있거나 스프린트 기간이 겹칠 때)."""


def count():
    db = get_db()
    return {name: db[name].count_documents({"sample": True}) for name in SAMPLE_COLLECTIONS}


def insert():
    """샘플을 넣고, 컬렉션별로 넣은 개수를 돌려줘요."""
    db = get_db()
    if any(count().values()):
        raise SampleDataError("샘플 데이터가 이미 있어요. 'flask sample-data --clear'로 지운 뒤 다시 넣어 주세요.")
    for s in SPRINTS:
        if db.sprints.find_one({"start_date": {"$lte": s["end_date"]}, "end_date": {"$gte": s["start_date"]}}):
            raise SampleDataError(f"{s['start_date']}~{s['end_date']}와 기간이 겹치는 스프린트가 있어서 넣지 않았어요.")

    member_ids = {m["name"]: m["_id"] for m in db.members.find()}

    sprint_ids = {}
    for s in SPRINTS:
        created = _at(s["start_date"][5:], 10)
        retro_at = _at(s["end_date"][5:], 18)
        doc = {
            "goal": s["goal"], "start_date": s["start_date"], "end_date": s["end_date"],
            "roles": [{"member_id": member_ids[name], "role": role}
                      for name, role in s["roles"].items() if name in member_ids],
            "retro": {"keep": s["keep"], "problem": s["problem"], "updated_at": retro_at},
            "tries": [{"text": text, "done": done} for text, done in s["tries"]],
            "created_at": created, "updated_at": retro_at, "sample": True,
        }
        sprint_ids[s["key"]] = db.sprints.insert_one(doc).inserted_id

    posts = comments = 0
    for p in POSTS:
        author = member_ids.get(p["author"])
        if author is None:
            continue
        post_id = db.posts.insert_one({
            "author_id": author, "sprint_id": sprint_ids[p["sprint"]],
            "title": p["title"], "content": p["content"], "tags": p.get("tags", []),
            "created_at": p["at"], "updated_at": p["at"], "sample": True,
        }).inserted_id
        posts += 1
        for i, (name, content) in enumerate(p["comments"]):
            if name in member_ids:
                db.comments.insert_one({
                    "post_id": post_id, "author_id": member_ids[name], "content": content,
                    "created_at": p["at"].replace(minute=10 + i * 7), "sample": True,
                })
                comments += 1

    core_times = 0
    for date, time, topic, note, by in CORE_TIMES:
        if db.core_times.find_one({"date": date}):
            continue  # 그날 실제 기록이 있으면 건드리지 않아요
        at = _at(date[5:], int(time[:2]), int(time[3:]))
        db.core_times.insert_one({
            "date": date, "time": time, "topic": topic, "note": note,
            "updated_by": member_ids.get(by), "created_at": at, "updated_at": at, "sample": True,
        })
        core_times += 1

    return {"sprints": len(sprint_ids), "posts": posts, "comments": comments, "core_times": core_times}


def clear():
    """샘플만 지우고, 컬렉션별로 지운 개수를 돌려줘요.
    샘플 글에 누가 실제로 단 댓글도 글과 함께 지워요."""
    db = get_db()
    sample_post_ids = [p["_id"] for p in db.posts.find({"sample": True}, {"_id": 1})]
    sample_sprint_ids = [s["_id"] for s in db.sprints.find({"sample": True}, {"_id": 1})]
    result = {
        "comments": db.comments.delete_many(
            {"$or": [{"sample": True}, {"post_id": {"$in": sample_post_ids}}]}).deleted_count,
        "posts": db.posts.delete_many({"sample": True}).deleted_count,
        "sprints": db.sprints.delete_many({"sample": True}).deleted_count,
        "core_times": db.core_times.delete_many({"sample": True}).deleted_count,
    }
    # 실제 글이 샘플 스프린트에 연결돼 있었다면 연결만 풀어요
    db.posts.update_many({"sprint_id": {"$in": sample_sprint_ids}}, {"$set": {"sprint_id": None}})
    return result
