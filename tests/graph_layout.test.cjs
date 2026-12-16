// 홈 그래프 배치(graph_layout.js): 의존성 없는 결정적 힘 기반 배치, 원점 중심 좌표, 맞춤 배율과 휠 확대·축소.
// 의존 모듈이 없어 단독으로 불러온다. 실행: node --experimental-vm-modules --test tests/graph_layout.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

async function layoutModule() {
  const file = path.join(__dirname, "../board/static/js/graph_layout.js");
  const mod = new vm.SourceTextModule(fs.readFileSync(file, "utf8"), { context: vm.createContext({ Math, Map, Number }) });
  await mod.link(() => { throw new Error("graph_layout.js는 다른 모듈을 가져오지 않는다"); });
  await mod.evaluate();
  return mod.namespace;
}

const ids = (n) => Array.from({ length: n }, (_, i) => `p${i}`);
const link = (source, target, score) => ({ source, target, score });
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const same = (a, b) => JSON.stringify([...a]) === JSON.stringify([...b]); // vm 컨텍스트가 달라도 값으로 비교

// 노드 상자(점+레이블)를 배율 s로 화면 영역(width×height) 위에 놓았을 때의 사각형.
function boxes(m, positions, s = 1, width = 0, height = 0) {
  const { width: bw, height: bh, dotY } = m.NODE_BOX;
  return [...positions.values()].map((p) => {
    const c = m.toScreen(p, s, width, height);
    return { l: c.x - bw / 2, r: c.x + bw / 2, t: c.y - dotY, b: c.y - dotY + bh };
  });
}
function assertNoOverlap(list) {
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      const A = list[i], B = list[j];
      assert.ok(A.r <= B.l + 1e-6 || B.r <= A.l + 1e-6 || A.b <= B.t + 1e-6 || B.b <= A.t + 1e-6, `상자 겹침 ${i},${j}`);
    }
  }
}

test("같은 데이터면 항상 같은 위치가 나온다", async () => {
  const links = [link("p0", "p1", 0.83), link("p2", "p3", 0.9)];
  const a = (await layoutModule()).layoutGraph(ids(6), links, 0.8);
  const b = (await layoutModule()).layoutGraph(ids(6), links, 0.8);
  assert.ok(same(a.positions, b.positions));
  assert.deepEqual([...a.positions.keys()], ids(6));
});

test("좌표는 원점 중심이다: 점 중심들의 경계 상자 가운데가 (0, 0)", async () => {
  const m = await layoutModule();
  for (const n of [1, 2, 5, 12]) {
    const pts = [...m.layoutGraph(ids(n), [link("p0", "p1", 0.9)], 0.8).positions.values()];
    const cx = (Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2;
    const cy = (Math.min(...pts.map((p) => p.y)) + Math.max(...pts.map((p) => p.y))) / 2;
    assert.ok(Math.abs(cx) < 1e-6 && Math.abs(cy) < 1e-6, `n=${n} 중심 ${cx}, ${cy}`);
  }
});

test("연결된 점은 연결 안 된 어떤 두 점보다 가깝고, 연결 없는 점은 무리에서 떨어진다", async () => {
  const m = await layoutModule();
  const all = ids(5);
  const p = m.layoutGraph(all, [link("p0", "p1", 0.83)], 0.8).positions;
  const linked = dist(p.get("p0"), p.get("p1"));
  for (let i = 0; i < all.length; i++) {
    for (let j = i + 1; j < all.length; j++) {
      if (i === 0 && j === 1) continue;
      assert.ok(linked < dist(p.get(all[i]), p.get(all[j])), `${all[i]}-${all[j]}`);
    }
  }
});

test("실제 세 관련 Notebook의 점수 순서가 홈 배치 거리에서 읽힌다", async () => {
  const m = await layoutModule();
  const links = [link("mcp", "llm", 0.8682), link("rag", "llm", 0.8294), link("rag", "mcp", 0.7752)];
  const p = m.layoutGraph(["llm", "mcp", "rag", "tcp", "btree"], links, 0.77).positions;
  const d = (a, b) => dist(p.get(a), p.get(b));
  assert.ok(d("mcp", "llm") < d("rag", "llm") && d("rag", "llm") < d("rag", "mcp"));
  assertNoOverlap(boxes(m, p));
});

test("점수가 높은 연결일수록 더 가깝다", async () => {
  const m = await layoutModule();
  const p = m.layoutGraph(ids(5), [link("p0", "p1", 0.98), link("p2", "p3", 0.81)], 0.8).positions;
  assert.ok(dist(p.get("p0"), p.get("p1")) < dist(p.get("p2"), p.get("p3")));
});

test("배치 자체(배율 1)에서 점·레이블 상자가 겹치지 않는다, 연결이 0개여도", async () => {
  const m = await layoutModule();
  for (const n of [1, 2, 3, 5, 8, 12, 20]) {
    const all = ids(n);
    assertNoOverlap(boxes(m, m.layoutGraph(all, all.slice(1).map((id, i) => link(all[i % 3], id, 0.8 + (i % 5) / 25)), 0.8).positions));
    assertNoOverlap(boxes(m, m.layoutGraph(all, [], 0.8).positions));
  }
  const star = ids(40); // 한 점에 모두 연결되어 가운데로 몰리는 경우
  assertNoOverlap(boxes(m, m.layoutGraph(star, star.slice(1).map((id) => link("p0", id, 0.85)), 0.8).positions));
});

test("맞춤 배율에서 모든 점·레이블이 영역 안에 있고, 공간이 넉넉하면 최대 배율에서 멈춘다", async () => {
  const m = await layoutModule();
  for (const [w, h] of [[334, 360], [780, 600], [1200, 300], [200, 150]]) {
    for (const n of [1, 2, 5, 12]) {
      const { positions } = m.layoutGraph(ids(n), [link("p0", "p1", 0.9)], 0.8);
      const s = m.fitScale(positions, w, h);
      assert.ok(s > 0 && s <= m.FIT_MAX, `${w}x${h} n=${n} s=${s}`);
      if (w >= m.NODE_BOX.width && h >= m.NODE_BOX.height) {
        for (const b of boxes(m, positions, s, w, h)) {
          assert.ok(b.l >= -1e-6 && b.r <= w + 1e-6 && b.t >= -1e-6 && b.b <= h + 1e-6, `${w}x${h} n=${n} 영역 밖`);
        }
      }
    }
  }
  assert.equal(m.fitScale(m.layoutGraph(["p0"], [], 0.8).positions, 780, 600), m.FIT_MAX);
  // 맞춤 배율이 1 이상이면 점 사이 거리만 늘어나므로 겹치지 않는다(1 미만이면 겹칠 수 있어 확대해서 본다).
  const five = m.layoutGraph(ids(5), [link("p0", "p1", 0.83)], 0.8).positions;
  assert.ok(m.fitScale(five, 712, 638) >= 1);
  assertNoOverlap(boxes(m, five, m.fitScale(five, 712, 638), 712, 638));
});

test("원점은 어떤 배율에서도 영역 가운데에 그려지고, 다른 점은 배율만큼 가운데에서 멀어진다", async () => {
  const m = await layoutModule();
  for (const s of [0.5, 1, 2.75]) {
    const o = m.toScreen({ x: 0, y: 0 }, s, 600, 400);
    assert.equal(o.x, 300);
    assert.equal(o.y, 200);
  }
  const a = m.toScreen({ x: 10, y: -20 }, 1, 600, 400), b = m.toScreen({ x: 10, y: -20 }, 3, 600, 400);
  assert.deepEqual([a.x - 300, a.y - 200].map((v) => v * 3), [b.x - 300, b.y - 200]);
});

test("피봇은 그래프 영역 중앙에서 뷰포트 10%만큼 위·왼쪽이고, 화면 밖이나 헤더 아래로 가지 않는다", async () => {
  const m = await layoutModule();
  assert.equal(m.PIVOT_SHIFT, 0.1);
  const area = { left: 680, top: 140, width: 712, height: 638 };
  const p = m.pivotPoint(area, 1440, 900, 68);
  assert.ok(Math.abs(p.x - (680 + 356 - 144)) < 1e-9 && Math.abs(p.y - (140 + 319 - 90)) < 1e-9, JSON.stringify(p));
  const clamped = m.pivotPoint({ left: -500, top: 0, width: 100, height: 40 }, 390, 844, 102);
  assert.equal(clamped.x, 0);
  assert.equal(clamped.y, 102, "헤더 아래(가려지는 곳)로 가지 않는다");
  const low = m.pivotPoint({ left: 2000, top: 2000, width: 100, height: 100 }, 390, 844, 102);
  assert.deepEqual([low.x, low.y], [390, 844]);
});

test("휠로 확대·축소하고 배율은 0.5~3배에 갇힌다, 트랙패드 핀치의 작은 값도 반영한다", async () => {
  const m = await layoutModule();
  assert.equal(m.ZOOM_MIN, 0.5);
  assert.equal(m.ZOOM_MAX, 3);
  assert.ok(m.zoomBy(1, -100) > 1, "위로 굴리면 확대");
  assert.ok(m.zoomBy(1, 100) < 1, "아래로 굴리면 축소");
  assert.ok(m.zoomBy(1, -3, true) > m.zoomBy(1, -3), "핀치(ctrlKey)는 작은 값도 크게 반영");
  let z = 1;
  for (let i = 0; i < 100; i++) z = m.zoomBy(z, -500);
  assert.equal(z, 3);
  for (let i = 0; i < 100; i++) z = m.zoomBy(z, 500);
  assert.equal(z, 0.5);
  assert.equal(m.zoomBy(1, 0), 1);
});

test("목록에 없는 글을 가리키는 연결은 무시한다", async () => {
  const m = await layoutModule();
  assert.ok(same(m.layoutGraph(ids(3), [link("p0", "ghost", 0.95)], 0.8).positions, m.layoutGraph(ids(3), [], 0.8).positions));
});

// 3차 가이드 그래프(G28): 포커스 노드 상자가 영역 밖이면 상자 전체가 보이게 하는 최소 이동량.
test("revealOffset은 영역 안 상자는 그대로 두고, 밖의 상자는 여백까지 들어오게 하는 최소 이동을 준다", async () => {
  const m = await layoutModule();
  const area = { width: 600, height: 400 };
  const box = (l, t) => ({ left: l, top: t, right: l + 112, bottom: t + 66 });
  assert.deepEqual({ ...m.revealOffset(box(100, 100), area) }, { dx: 0, dy: 0 });
  assert.deepEqual({ ...m.revealOffset(box(-50, 100), area) }, { dx: 58, dy: 0 });  // 왼쪽 밖 → 오른쪽으로(여백 8)
  assert.deepEqual({ ...m.revealOffset(box(550, 380), area) }, { dx: -70, dy: -54 }); // 오른쪽·아래 밖
  assert.deepEqual({ ...m.revealOffset(box(100, -20), area) }, { dx: 0, dy: 28 });
});

test("50개 배치는 결정적이고 200ms 안에 끝난다(V30-7의 자동 하한)", async () => {
  const m = await layoutModule();
  const links = ids(50).slice(1).map((id, i) => link(`p${i}`, id, 0.85));
  const start = performance.now();
  const a = m.layoutGraph(ids(50), links, 0.8).positions;
  const ms = performance.now() - start;
  assert.ok(same(a, m.layoutGraph(ids(50), links, 0.8).positions));
  assert.ok(ms < 200, `${ms.toFixed(1)}ms`);
});

// 수정 Task 2(2026-12-16): 그래프마다 중요도가 가장 높은 노드를 원점(영역 가운데)에 둔다. 동점은 id 오름차순.
test("linkCounts는 표시된 노드 사이의 유효한 연결만 쌍마다 한 번 센다(자기·목록 밖·역방향 중복 제외)", async () => {
  const m = await layoutModule();
  const counts = m.linkCounts(ids(4), [link("p0", "p1", 0.9), link("p1", "p0", 0.9), link("p1", "p2", 0.85),
    link("p1", "p1", 1), link("p2", "ghost", 0.95), link("ghost", "p3", 0.95)]);
  assert.deepEqual([...counts], [["p0", 1], ["p1", 2], ["p2", 1], ["p3", 0]]);
});

test("centerId는 중요도가 가장 큰 id를 고르고 동점은 입력 순서와 상관없이 id 오름차순, 빈 목록은 null", async () => {
  const m = await layoutModule();
  const weight = (w) => (id) => w[id] ?? 0;
  assert.equal(m.centerId(["p2", "p0", "p1"], weight({ p1: 3, p2: 1 })), "p1");
  assert.equal(m.centerId(["p2", "p1", "p0"], weight({ p1: 2, p2: 2 })), "p1");
  assert.equal(m.centerId(["p2", "p0", "p1"], weight({})), "p0"); // 연결 없음(전체 동점)
  assert.equal(m.centerId(["p0"], weight({})), "p0");
  assert.equal(m.centerId([], weight({})), null);
});

test("중심 노드를 주면 그 노드가 원점(0, 0)에 오고, 배치는 결정적이며 상자는 겹치지 않는다(0·1·다수, 연결 없음 포함)", async () => {
  const m = await layoutModule();
  assert.equal(m.layoutGraph([], [], 0.8, null).positions.size, 0);
  for (const n of [1, 2, 3, 5, 12, 40]) {
    const all = ids(n);
    const chain = all.slice(1).map((id, i) => link(all[i], id, 0.8 + (i % 5) / 25));
    for (const links of [[], chain]) {
      const c = all[Math.floor(n / 2)];
      const a = m.layoutGraph(all, links, 0.8, c).positions;
      assert.deepEqual([...a.keys()], all, "입력 순서 유지");
      assert.ok(Math.abs(a.get(c).x) < 1e-9 && Math.abs(a.get(c).y) < 1e-9, `n=${n} 중심 ${JSON.stringify(a.get(c))}`);
      assert.ok(same(a, m.layoutGraph(all, links, 0.8, c).positions));
      assertNoOverlap(boxes(m, a));
    }
  }
  // 목록에 없는 중심 id는 무시한다(기존 경계 상자 가운데 원점)
  assert.ok(same(m.layoutGraph(ids(5), [], 0.8, "ghost").positions, m.layoutGraph(ids(5), [], 0.8).positions));
});

test("중심 노드는 맞춤 배율·회전 뒤에도 영역 가운데에 그려지고 모든 상자는 영역 안이다(데스크톱·모바일)", async () => {
  const m = await layoutModule();
  const all = ids(8);
  const links = all.slice(1).map((id) => link("p3", id, 0.85));
  const { positions } = m.layoutGraph(all, links, 0.8, "p3");
  for (const [w, h] of [[712, 638], [358, 290]]) {
    for (const deg of [0, 45, 90]) {
      const c = Math.cos((deg * Math.PI) / 180), s = Math.sin((deg * Math.PI) / 180);
      const turned = new Map([...positions].map(([id, { x, y }]) => [id, { x: x * c - y * s, y: x * s + y * c }]));
      const k = m.fitScale(turned, w, h);
      const at = m.toScreen(turned.get("p3"), k, w, h);
      assert.ok(Math.abs(at.x - w / 2) < 1e-9 && Math.abs(at.y - h / 2) < 1e-9, `${w}x${h} ${deg}°`);
      for (const b of boxes(m, turned, k, w, h)) assert.ok(b.l >= -1e-6 && b.r <= w + 1e-6 && b.t >= -1e-6 && b.b <= h + 1e-6, `${w}x${h} ${deg}° 영역 밖`);
    }
  }
});

// 수정 Task 3(2026-12-16): 점 크기는 학습 점수·우선순위가 아니라 중요도(연결 수·태그 노트 수)를 완만하게(제곱근) 반영한다.
test("importanceSize는 0이면 최솟값, 중요도가 클수록 커지되 완만하고 최댓값에서 멈추며 같은 중요도는 같은 크기다", async () => {
  const m = await layoutModule();
  const scale = { min: 7, max: 15, step: 2 };
  const sizes = [0, 1, 2, 3, 4, 9, 16, 100].map((w) => m.importanceSize(w, scale));
  assert.equal(sizes[0], 7);
  assert.equal(m.importanceSize(-3, scale), 7);
  for (let i = 1; i < sizes.length; i++) assert.ok(sizes[i] >= sizes[i - 1], sizes.join(","));
  assert.ok(sizes[1] - sizes[0] <= 2, "연결 1개는 조금만 커진다");
  assert.equal(sizes.at(-1), 15);
  assert.ok(sizes.every((v) => Number.isInteger(v * 10)), "0.1px 단위");
  assert.ok(sizes[1] < sizes[2] && sizes[2] < sizes[3], "작은 차이(연결 1·2·3개)도 구분된다");
  assert.equal(m.importanceSize(3, scale), m.importanceSize(3, scale));
});

// 수정 Task 5(2026-12-16): 실제 홈 샘플(2026-12-16 GET /api/graph/links, 노트 13개·연결 48개·고립 2개, id 익명화).
// 연결 무리는 서로 짓눌리고(1+8배 인력) 고립 노드는 무리 전체의 먼 밀어내기에 멀리 밀려 맞춤 배율이 작아졌다.
const SAMPLE_IDS = Array.from({ length: 13 }, (_, i) => `n${String(i).padStart(2, "0")}`);
const SAMPLE_LINKS = [["n02","n03",0.8951],["n03","n06",0.8949],["n02","n06",0.8927],["n00","n01",0.8899],["n01","n02",0.8894],["n06","n07",0.8882],["n00","n07",0.8862],["n02","n05",0.8822],["n05","n06",0.8785],["n05","n10",0.8726],["n02","n07",0.8715],["n03","n04",0.8696],["n01","n06",0.8683],["n08","n12",0.8682],["n03","n05",0.8667],["n06","n12",0.8661],["n01","n05",0.8646],["n01","n07",0.8641],["n02","n04",0.8596],["n03","n07",0.8566],["n00","n02",0.8547],["n05","n07",0.8527],["n04","n05",0.8496],["n04","n06",0.8487],["n01","n03",0.8464],["n05","n12",0.8333],["n00","n06",0.8317],["n10","n12",0.8294],["n02","n12",0.8282],["n01","n04",0.8272],["n03","n12",0.8264],["n00","n05",0.8248],["n06","n10",0.8172],["n06","n08",0.8163],["n01","n12",0.8142],["n04","n07",0.8131],["n07","n12",0.8122],["n04","n10",0.8104],["n04","n12",0.8092],["n02","n10",0.809],["n00","n03",0.8025],["n00","n12",0.8012],["n03","n10",0.8012],["n01","n10",0.7867],["n00","n04",0.7825],["n08","n10",0.7752],["n02","n08",0.7723],["n03","n08",0.7714]]
  .map(([a, b, score]) => link(a, b, score));

test("실제 홈 샘플: 연결 무리는 덜 짓눌리고 고립 노드는 덜 멀어져 최근접 거리 간극이 좁다(강한 연결이 여전히 가깝다)", async () => {
  const m = await layoutModule();
  const deg = m.linkCounts(SAMPLE_IDS, SAMPLE_LINKS);
  const p = m.layoutGraph(SAMPLE_IDS, SAMPLE_LINKS, 0.77, m.centerId(SAMPLE_IDS, (id) => deg.get(id))).positions;
  const nn = new Map(SAMPLE_IDS.map((a) => [a, Math.min(...SAMPLE_IDS.filter((b) => b !== a).map((b) => dist(p.get(a), p.get(b))))]));
  const linkD = SAMPLE_LINKS.map((l) => dist(p.get(l.source), p.get(l.target)));
  const median = [...linkD].sort((a, b) => a - b)[linkD.length >> 1];
  const nnAll = [...nn.values()];
  // 이전 배치(인력 1+8배, 밀어내기 거리 무제한): 최근접 최대/최소 6.4배, 고립 최근접 = 연결 중앙값의 2.6배,
  // 홈 데스크톱(712×638) 맞춤 화면에서 가장 가까운 연결 30px, 모바일(358×380) 15px.
  assert.ok(Math.max(...nnAll) / Math.min(...nnAll) <= 5, `최근접 간극 ${(Math.max(...nnAll) / Math.min(...nnAll)).toFixed(2)}`);
  for (const iso of ["n09", "n11"]) {
    assert.equal(deg.get(iso), 0);
    assert.ok(nn.get(iso) <= 2.2 * median, `${iso} 최근접 ${nn.get(iso).toFixed(0)} / 연결 중앙값 ${median.toFixed(0)}`);
    assert.ok(nn.get(iso) >= median, `${iso}는 여전히 무리에서 떨어진다`);
  }
  for (const [w, h, min] of [[712, 638, 45], [358, 380, 20]]) {
    const px = Math.min(...linkD) * m.fitScale(p, w, h);
    assert.ok(px >= min, `${w}×${h} 가장 가까운 연결 ${px.toFixed(0)}px`);
  }
  // 점수 상위 1/3 연결의 평균 거리 < 하위 1/3(배치 제약 때문에 모든 쌍의 순서는 보장하지 않는다)
  const third = Math.floor(SAMPLE_LINKS.length / 3), mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  assert.ok(mean(linkD.slice(0, third)) < mean(linkD.slice(-third)), `${mean(linkD.slice(0, third)).toFixed(0)} ${mean(linkD.slice(-third)).toFixed(0)}`);
  assertNoOverlap(boxes(m, p));
  assert.ok(same(p, m.layoutGraph(SAMPLE_IDS, SAMPLE_LINKS, 0.77, m.centerId(SAMPLE_IDS, (id) => deg.get(id))).positions));
});

// 그래프 배치 개편(2026-12-16): 중심 노드 기준 방향이 반원에 쏠리면 360°로 퍼뜨린다. 거리(중심과의 유사도 의미)는 두고 각도만,
// 각도 순서를 지키며 최소로 바꾼다. 관측 기준: 가장 큰 빈 호 ≤ 90° + 180°/m (m = 중심 밖 노드 수, 3 이상) — 늘 반원보다 작다.
const DEG = Math.PI / 180;
const maxArc = (angles) => {
  const a = [...angles].map((v) => ((v % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)).sort((x, y) => x - y);
  return Math.max(...a.map((v, i) => (i + 1 < a.length ? a[i + 1] : a[0] + 2 * Math.PI) - v));
};
const arcBound = (m) => Math.PI / 2 + Math.PI / m;
const cyclicOrder = (angles) => angles.map((v, i) => [((v % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI), i]).sort((x, y) => x[0] - y[0] || x[1] - y[1]).map(([, i]) => i);
const sameCycle = (a, b) => { const k = b.indexOf(a[0]); return a.every((v, i) => v === b[(k + i) % b.length]); };

test("spreadAngles: 0·1·2개와 이미 고른(빈 호가 한도 안) 각도는 그대로 둔다", async () => {
  const m = await layoutModule();
  for (const input of [[], [1.2], [0.1, 0.4], [0, 100 * DEG, 200 * DEG, 300 * DEG], [0, 120 * DEG, 240 * DEG]]) {
    assert.deepEqual([...m.spreadAngles(input)], input);
  }
});

test("spreadAngles: 반원·한 점에 쏠린 방향을 빈 호 한도 안으로 퍼뜨리고 순환 순서를 지키며 결정적이다", async () => {
  const m = await layoutModule();
  const cases = [
    [0, 30, 60, 90, 120, 150].map((d) => d * DEG), // 반원
    [10, 20, 25, 170].map((d) => d * DEG),          // 반원 안 불균등
    Array(5).fill(0.7),                              // 같은 각도(순서는 입력 순)
    [350, 355, 0, 5, 10].map((d) => d * DEG),        // 0° 경계를 걸친 쏠림
  ];
  for (const input of cases) {
    const out = [...m.spreadAngles(input)];
    assert.equal(out.length, input.length);
    assert.ok(maxArc(out) <= arcBound(input.length) + 1e-9, `빈 호 ${(maxArc(out) / DEG).toFixed(1)}° > ${(arcBound(input.length) / DEG).toFixed(1)}°`);
    assert.ok(sameCycle(cyclicOrder(input), cyclicOrder(out)), "순환 순서 유지");
    assert.deepEqual([...m.spreadAngles(input)], out);
  }
  // 최소 변형: 한도를 겨우 넘는 경우는 한도에 딱 맞출 만큼만 바꾼다(완전 균등까지 가지 않는다)
  const near = [0, 60, 120, 180, 210].map((d) => d * DEG); // m=5 한도 126°, 빈 호 150°
  const out = [...m.spreadAngles(near)];
  assert.ok(Math.abs(maxArc(out) - arcBound(5)) < 1e-9);
});

test("중심을 준 힘 배치(spread)는 중심 밖 방향의 가장 큰 빈 호가 한도 안이고, 중심과의 거리는 크게 바꾸지 않는다", async () => {
  const m = await layoutModule();
  for (const n of [4, 5, 6, 8, 12]) {
    const ids = Array.from({ length: n }, (_, i) => `p${i}`);
    for (const [name, links] of [["사슬", ids.slice(1).map((id, i) => link(`p${i}`, id, 0.85))], ["연결 없음", []]]) {
      const deg = m.linkCounts(ids, links), c = m.centerId(ids, (id) => deg.get(id));
      const plain = m.layoutGraph(ids, links, 0.8, c).positions;
      const p = m.layoutGraph(ids, links, 0.8, c, { spread: true }).positions;
      assert.ok(Math.abs(p.get(c).x) < 1e-9 && Math.abs(p.get(c).y) < 1e-9, "중심은 원점");
      const others = ids.filter((id) => id !== c);
      const arc = maxArc(others.map((id) => Math.atan2(p.get(id).y, p.get(id).x)));
      assert.ok(arc <= arcBound(others.length) + 5 * DEG, `${name} n=${n} 빈 호 ${(arc / DEG).toFixed(0)}°`);
      for (const id of others) { // 중심 거리는 겹침 풀기만큼만 바뀐다
        const r0 = Math.hypot(plain.get(id).x, plain.get(id).y), r1 = Math.hypot(p.get(id).x, p.get(id).y);
        assert.ok(Math.abs(r1 - r0) <= Math.max(0.35 * r0, m.NODE_BOX.height), `${name} n=${n} ${id} 거리 ${r0.toFixed(0)}→${r1.toFixed(0)}`);
      }
      assertNoOverlap(boxes(m, p));
      assert.ok(same(p, m.layoutGraph(ids, links, 0.8, c, { spread: true }).positions));
    }
  }
  // 실제 홈 샘플은 이미 고르게 퍼져(빈 호 86°) 결과가 바뀌지 않는다
  const deg = m.linkCounts(SAMPLE_IDS, SAMPLE_LINKS), c = m.centerId(SAMPLE_IDS, (id) => deg.get(id));
  assert.ok(same(m.layoutGraph(SAMPLE_IDS, SAMPLE_LINKS, 0.77, c, { spread: true }).positions, m.layoutGraph(SAMPLE_IDS, SAMPLE_LINKS, 0.77, c).positions));
});
