# Astryx neutral 테마 (외부 파일, 직접 고치지 마세요)

- 출처: [meta/astryx](https://github.com/meta/astryx) npm 패키지 `@astryxdesign/theme-neutral@0.7.26` (MIT, Meta Platforms)
- `theme-neutral.css` = 패키지의 `dist/theme.css` 그대로. `fonts.css`, `fonts/` = 패키지의 Figtree 폰트 (SIL OFL 1.1, `fonts/figtree.LICENSE.txt`)
- Astryx의 React 컴포넌트는 쓰지 않습니다. 이 CSS가 주는 색·모서리·그림자 변수(`--color-*`, `--radius-*`, `--shadow-*`)만
  `app/static/css/style.css`의 `:root`에서 가져다 씁니다.
- 적용 조건: `<html data-astryx-theme="neutral" data-theme="light">` (app/templates/base.html)
- 업데이트: `npm pack @astryxdesign/theme-neutral@<버전>` → 압축을 풀어 위 파일들을 바꿔 넣기
