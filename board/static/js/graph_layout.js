// 홈 그래프 배치: 의존성 없는 작은 힘 기반 배치(Fruchterman–Reingold 방식). 무작위 없이 순서 기반 초기 위치와
// 고정 반복 횟수를 써서 같은 데이터면 항상 같은 위치가 나온다. 결과는 원점(0, 0) 중심의 px 좌표이고,
// 화면에서는 영역 가운데를 원점으로 (맞춤 배율 × 확대 배율)만큼 점 사이 거리만 늘리거나 줄인다.

// 기준 정사각형 한 변의 최소값(px): 이 안에서 점·레이블 상자가 겹치지 않게 배치한다.
const REF_SIZE = 320;
export const FIT_MAX = 2; // 공간이 넉넉해도 맞춤 배율은 2배까지만
export const ZOOM_MIN = 0.5;
export const ZOOM_MAX = 3;
// 피봇(원점을 그리는 화면 위치): 오른쪽 그래프 영역 가운데에서 뷰포트 크기의 이 비율만큼 위·왼쪽.
export const PIVOT_SHIFT = 0.1;
// 노드 하나가 차지하는 상자(px): 레이블 폭 6.5rem + 여백, 점 16px + 6px + 레이블 2줄(18px) + 여백. 점 중심은 위에서 8px.
export const NODE_BOX = { width: 112, height: 66, dotY: 8 };
const ITERATIONS = 300;
// 수정 Task 5(2026-12-16, 실제 홈 샘플로 조정): 연결 무리 과밀·연결 없는 점 과다 분산 완화.
// ATTRACT: 최고 점수 연결의 추가 인력 배수(이전 8 → 연결 무리가 상자 크기까지 짓눌렸다).
// REPEL_RANGE: 밀어내기를 이상 간격 k의 몇 배 안에서만 쓰는지(Fruchterman–Reingold 원 논문의 2k 한도).
const ATTRACT = 4;
const REPEL_RANGE = 2;

// 노드마다 표시된 다른 노드와의 유효한 연결 수(자기 연결·목록 밖·같은 쌍 중복 제외).
export function linkCounts(ids, links) {
  const counts = new Map(ids.map((id) => [id, 0]));
  const pairs = new Set();
  for (const { source, target } of links) {
    const key = JSON.stringify([source, target].sort());
    if (source === target || !counts.has(source) || !counts.has(target) || pairs.has(key)) continue;
    pairs.add(key);
    counts.set(source, counts.get(source) + 1);
    counts.set(target, counts.get(target) + 1);
  }
  return counts;
}

// 중요도(weight(id))가 가장 큰 노드 id. 동점은 id 오름차순 첫 노드라 입력 순서와 상관없이 같다. 빈 목록은 null.
export function centerId(ids, weight) {
  let best = null;
  for (const id of ids) {
    if (best === null || weight(id) > weight(best) || (weight(id) === weight(best) && id < best)) best = id;
  }
  return best;
}

// 점 지름(px): 중요도(연결 수·노트 수)의 제곱근으로 완만하게 키우고 max에서 멈춘다. 0·음수는 min, 같은 중요도는 같은 크기.
// 학습 점수·학습 우선순위는 크기에 쓰지 않는다(온도 색만).
export function importanceSize(weight, { min, max, step }) {
  // 0.1px 단위: 정수로 반올림하면 연결 1·2개(또는 노트 2·3개)가 같은 크기로 뭉친다.
  return Math.min(max, Math.round((min + step * Math.sqrt(Math.max(0, weight))) * 10) / 10);
}

// 중심 기준 방향(라디안) 퍼뜨리기: 가장 큰 빈 호가 90° + 180°/m(m = 방향 수, 늘 반원보다 작다)를 넘으면,
// 순환 순서를 지킨 채 같은 간격 배치 쪽으로 그 한도에 딱 맞을 만큼만(α) 옮긴다. 이미 고르면 그대로, 2개 이하는 그대로.
// 간격 g → (1−α)g + α·360°/m 이라 순서가 바뀌지 않고, 같은 간격 배치의 회전은 전체 이동량(제곱합)이 가장 작은 쪽이다.
// 같은 각도는 입력 순서로 정렬해 결정적이다. 벡터 길이(중심 거리)는 다루지 않는다.
export function spreadAngles(angles) {
  const m = angles.length, TAU = 2 * Math.PI;
  if (m < 3) return [...angles];
  const norm = (a) => ((a % TAU) + TAU) % TAU;
  const order = angles.map((a, i) => [norm(a), i]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const theta = order.map(([a]) => a), even = TAU / m, limit = Math.PI / 2 + Math.PI / m;
  const gaps = theta.map((a, k) => (k + 1 < m ? theta[k + 1] : theta[0] + TAU) - a);
  const alpha = Math.min(1, Math.max(0, ...gaps.map((g) => (g > limit ? (g - limit) / (g - even) : 0))));
  if (!alpha) return [...angles];
  const shift = theta.reduce((sum, a, k) => sum + a - k * even, 0) / m; // 같은 간격 배치의 회전(평균 편차 0)
  const out = [...angles];
  order.forEach(([, i], k) => { out[i] = theta[k] - alpha * (theta[k] - k * even - shift); });
  return out;
}

// center: 원점(화면 영역 가운데)에 둘 노드 id. 없거나 목록 밖이면 경계 상자 가운데가 원점이다.
// spread: 중심 밖 노드 방향이 반원에 쏠리면 중심과의 거리는 두고 방향만 퍼뜨린 뒤(spreadAngles) 상자 겹침을 다시 푼다.
export function layoutGraph(ids, links, minScore, center = null, { spread = false } = {}) {
  const n = ids.length;
  const { width: bw, height: bh, dotY } = NODE_BOX;
  // 노드 수에 맞춰 상자 면적의 6배를 확보한 정사각형(가로 영역·세로 영역 어디에나 맞추기 쉽게).
  const W = Math.max(REF_SIZE, Math.ceil(Math.sqrt(n * bw * bh * 6))), H = W;
  const index = new Map(ids.map((id, i) => [id, i]));
  const edges = links.filter((l) => index.has(l.source) && index.has(l.target) && l.source !== l.target)
    // 당기는 힘: 기준값이면 1, 점수가 높을수록 최대 1+ATTRACT배 세다(높은 점수가 더 가깝다). 밀어내기·상자 충돌 제약은 유지한다.
    .map((l) => [index.get(l.source), index.get(l.target), 1 + ATTRACT * Math.max(0, Math.min(1, (l.score - minScore) / (1 - minScore)))]);
  const minX = bw / 2, maxX = W - bw / 2, minY = dotY, maxY = H - (bh - dotY);
  const clamp = (p) => {
    p.x = Math.max(minX, Math.min(maxX, p.x));
    p.y = Math.max(minY, Math.min(maxY, p.y));
  };

  // 순서 기반 초기 위치: 가운데에서 황금각 나선으로 퍼진다.
  const cx = W / 2, cy = H / 2, step = Math.min(W, H) / (2 * Math.sqrt(n + 1));
  const pos = ids.map((_, i) => {
    const r = n === 1 ? 0 : step * Math.sqrt(i + 0.5), a = i * 2.399963;
    const p = { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
    clamp(p);
    return p;
  });

  const k = Math.sqrt((W * H) / Math.max(n, 1)); // 이상적인 간격
  const gravity = (1.5 * k) / W;
  for (let it = 0; it < ITERATIONS; it++) {
    const temp = (W / 8) * (1 - it / ITERATIONS) + 0.5;
    const disp = pos.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) { // 가까운 점끼리 밀어낸다
        const dx = pos[i].x - pos[j].x, dy = pos[i].y - pos[j].y, d = Math.max(Math.hypot(dx, dy), 0.01);
        if (d > REPEL_RANGE * k) continue; // 먼 무리 전체의 밀어내기가 쌓여 연결 없는 점이 멀리 튕겨 나가지 않게
        const f = (k * k) / d;
        disp[i].x += (dx / d) * f; disp[i].y += (dy / d) * f;
        disp[j].x -= (dx / d) * f; disp[j].y -= (dy / d) * f;
      }
    }
    for (const [i, j, w] of edges) { // 연결된 점끼리 당긴다: 점수가 높을수록 세게
      const dx = pos[i].x - pos[j].x, dy = pos[i].y - pos[j].y, d = Math.max(Math.hypot(dx, dy), 0.01);
      const f = (w * d * d) / k;
      disp[i].x -= (dx / d) * f; disp[i].y -= (dy / d) * f;
      disp[j].x += (dx / d) * f; disp[j].y += (dy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      disp[i].x += (cx - pos[i].x) * gravity; // 가운데로 약하게 끌어 화면 밖으로 나가지 않게
      disp[i].y += (cy - pos[i].y) * gravity;
      const len = Math.hypot(disp[i].x, disp[i].y);
      if (len > 0) {
        pos[i].x += (disp[i].x / len) * Math.min(len, temp);
        pos[i].y += (disp[i].y / len) * Math.min(len, temp);
      }
      clamp(pos[i]);
    }
  }
  resolveOverlaps(pos, clamp);
  const c = index.get(center);
  if (spread && c !== undefined && n > 3) {
    const others = pos.map((_, i) => i).filter((i) => i !== c);
    const angles = others.map((i) => Math.atan2(pos[i].y - pos[c].y, pos[i].x - pos[c].x));
    const turned = spreadAngles(angles);
    if (turned.some((t, k) => t !== angles[k])) others.forEach((i, k) => { // 이미 고르면 좌표를 다시 계산하지 않는다
      const r = Math.hypot(pos[i].x - pos[c].x, pos[i].y - pos[c].y);
      pos[i] = { x: pos[c].x + r * Math.cos(turned[k]), y: pos[c].y + r * Math.sin(turned[k]) };
    });
    // 힘 배치용 정사각형 경계로는 자르지 않는다: 중심이 가장자리 쪽이면 돌린 방향이 잘려 다시 쏠린다(결과는 원점 기준, 화면 맞춤은 fitScale).
    if (turned.some((t, k) => t !== angles[k])) resolveOverlaps(pos, () => {});
  }
  // 중심 노드(없으면 점 중심들의 경계 상자 가운데)를 원점으로 옮긴다. 화면에서는 이 원점이 어떤 배율·회전에서도 영역 가운데에 온다.
  // 힘 배치 자체는 바꾸지 않고 평행 이동만 한다: 노드를 고정하면 점수 순 거리·삼각형 모양이 깨진다.
  const centerIndex = index.get(center);
  const ox = centerIndex !== undefined ? pos[centerIndex].x : n ? (Math.min(...pos.map((p) => p.x)) + Math.max(...pos.map((p) => p.x))) / 2 : 0;
  const oy = centerIndex !== undefined ? pos[centerIndex].y : n ? (Math.min(...pos.map((p) => p.y)) + Math.max(...pos.map((p) => p.y))) / 2 : 0;
  return { positions: new Map(ids.map((id, i) => [id, { x: pos[i].x - ox, y: pos[i].y - oy }])) };
}

// 영역(width×height px) 가운데를 원점으로 할 때 모든 점·레이블 상자가 영역 안에 드는 가장 큰 배율(최대 FIT_MAX).
// 점·레이블 크기는 배율과 상관없이 그대로다.
export function fitScale(positions, width, height) {
  const { width: bw, height: bh, dotY } = NODE_BOX;
  let scale = FIT_MAX;
  for (const { x, y } of positions.values()) {
    if (x) scale = Math.min(scale, (width / 2 - bw / 2) / Math.abs(x));
    if (y < 0) scale = Math.min(scale, (height / 2 - dotY) / -y);
    if (y > 0) scale = Math.min(scale, (height / 2 - (bh - dotY)) / y);
  }
  return Math.max(scale, 0.05); // 영역이 상자보다 작아도 0이나 음수 배율은 쓰지 않는다
}

// area: 오른쪽 그래프 영역의 화면 사각형. 피봇이 화면 밖이나 헤더 아래(minTop 위)로 가지 않게 막는다.
export function pivotPoint(area, viewportWidth, viewportHeight, minTop) {
  const x = area.left + area.width / 2 - PIVOT_SHIFT * viewportWidth;
  const y = area.top + area.height / 2 - PIVOT_SHIFT * viewportHeight;
  return { x: Math.max(0, Math.min(viewportWidth, x)), y: Math.max(minTop, Math.min(viewportHeight, y)) };
}

export function toScreen(p, scale, width, height) {
  return { x: width / 2 + scale * p.x, y: height / 2 + scale * p.y };
}

// 휠 한 번의 확대 배율. 트랙패드 핀치(ctrlKey)는 deltaY가 작아 더 크게 반영한다.
export function zoomBy(zoom, deltaY, pinch = false) {
  return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, zoom * Math.exp(-deltaY * (pinch ? 0.01 : 0.0015))));
}

// 마지막으로 점·레이블 상자 겹침을 짧은 축 방향으로 밀어 푼다. 한쪽이 영역 끝에 막히면 다른 쪽이 더 움직이고,
// 그래도 안 되면 다른 축으로 민다. 겹침이 남으면 테스트가 잡는다(상자 면적의 3배를 확보해 세로 여유가 있다).
function resolveOverlaps(pos, clamp) {
  const { width: bw, height: bh } = NODE_BOX;
  const push = (a, b, axis, need, dir) => {
    let moved = 0;
    for (const [p, sign, share] of [[a, -1, need / 2], [b, 1, need], [a, -1, need]]) {
      const before = p[axis];
      p[axis] += sign * dir * Math.min(share, need - moved);
      clamp(p);
      moved += Math.abs(p[axis] - before);
      if (moved >= need - 1e-9) return true;
    }
    return false;
  };
  for (let pass = 0; pass < 1000; pass++) {
    let moved = false;
    for (let i = 0; i < pos.length; i++) {
      for (let j = i + 1; j < pos.length; j++) {
        const dx = pos[j].x - pos[i].x, dy = pos[j].y - pos[i].y;
        const ox = bw - Math.abs(dx), oy = bh - Math.abs(dy);
        if (ox <= 0 || oy <= 0) continue;
        moved = true;
        const axes = [["x", ox + 0.01, dx >= 0 ? 1 : -1], ["y", oy + 0.01, dy >= 0 ? 1 : -1]];
        // 처음에는 덜 겹친 축으로, 그래도 맴돌면(가로 2칸에 세 점 등) 여유가 큰 세로로만 민다.
        if (ox / bw >= oy / bh || pass >= 100) axes.reverse();
        if (!push(pos[i], pos[j], ...axes[0])) push(pos[i], pos[j], ...axes[1]);
      }
    }
    if (!moved) return;
  }
}

// 영역(0,0 ~ width×height) 안에 상자(left/top/right/bottom) 전체가 보이게 하는 최소 이동량. 이미 보이면 0.
// 상자가 영역보다 크면 왼쪽·위를 우선 맞춘다. 키보드 포커스가 간 노드를 가리지 않게 쓸 때 margin만큼 띄운다.
export function revealOffset(box, area, margin = 8) {
  const axis = (lo, hi, size) => (lo < margin ? margin - lo : hi > size - margin ? Math.max(size - margin - hi, margin - lo) : 0);
  return { dx: axis(box.left, box.right, area.width), dy: axis(box.top, box.bottom, area.height) };
}

// 학습 가이드 추천 노드의 레이블 상자: 점 중심(x, y)과 반지름에서 gap만큼 떨어진 side(below·above·right·left) 쪽.
// CSS(.guide-node-caption[data-side])가 같은 기준으로 놓는다.
export const LABEL_SIDES = ["below", "above", "right", "left"];
export function labelBox({ x, y }, radius, side, { width, height, gap }) {
  const near = radius + gap;
  const left = side === "right" ? x + near : side === "left" ? x - near - width : x - width / 2;
  const top = side === "below" ? y + near : side === "above" ? y - near - height : y - height / 2;
  return { left, top, right: left + width, bottom: top + height };
}

const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

// 모든 레이블(호버·포커스로만 드러나는 것 포함)을 영역 안에, 서로·모든 점(호버 확대 1.25배)·장애물과 겹치지 않게 놓는다.
// points: [{x, y, r}] 순서대로 아래 → 위 → 오른쪽 → 왼쪽 중 첫 빈자리. 하나라도 못 놓으면 null(호출부가 배치를 바꾼다).
export function placeLabels(points, label, area, obstacles = []) {
  const taken = [...points.map(({ x, y, r }) => ({ left: x - 1.25 * r, top: y - 1.25 * r, right: x + 1.25 * r, bottom: y + 1.25 * r })),
    ...obstacles];
  const placed = [];
  for (const p of points) {
    const side = LABEL_SIDES.find((s) => {
      const box = labelBox(p, p.r, s, label);
      return box.left >= 0 && box.top >= 0 && box.right <= area.width && box.bottom <= area.height && !taken.some((o) => overlaps(box, o));
    });
    if (!side) return null;
    taken.push(labelBox(p, p.r, side, label));
    placed.push({ side });
  }
  return placed;
}
