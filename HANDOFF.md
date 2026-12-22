# 고창의 마블 3D · 인수인계 문서

다른 대화방(새 Claude 세션, 다른 컴퓨터)에서 이 프로젝트를 이어서 작업하기 위한 문서입니다.
마지막 정리: 2026-12-21

## 새 대화방에서 시작하는 법

1. 저장소를 받습니다.

   ```powershell
   git clone https://github.com/buksori123-lab/gochang-marble.git
   ```

2. 받은 폴더를 Claude Code에서 열고, 아래 문장을 그대로 붙여 넣습니다.

   > 이 저장소는 초등학생용 고창 관광 보드게임 "고창의 마블 3D"야. 먼저 HANDOFF.md와 README.md를 읽고 구조를 파악해 줘. 그다음 내가 요청하는 기능을 이어서 만들어 줘. 수정이 끝나면 `?local=1` 여러 탭으로 시험하고, 커밋하고 main에 푸시해 줘.

## 바로가기

| 항목 | 주소 |
|---|---|
| 실제 게임 (수업용) | https://buksori123-lab.github.io/gochang-marble/ |
| 깃허브 저장소 | https://github.com/buksori123-lab/gochang-marble |
| Firebase 콘솔 | https://console.firebase.google.com/project/gochang-marble |
| Claude 아티팩트 (한 기기 모드만 동작) | https://claude.ai/artifact/HEmBLnoHTVJdGsh3ACMqEz |

- 깃허브 페이지는 main 브랜치의 루트 폴더에서 배포됩니다. 푸시하고 1~2분 뒤에 반영됩니다.
- Firebase 프로젝트 ID는 `gochang-marble`이고, 무료 Spark 요금제입니다.

## 파일

| 파일 | 내용 |
|---|---|
| `index.html` | 게임 전체 (HTML + CSS + JS, 약 4000줄). 빌드 과정은 없습니다. |
| `firebase-config.js` | Firebase 웹 설정값. 웹에 공개해도 되는 값입니다. |
| `README.md` | 사용자용 설명: 규칙, 온라인 방 사용법, Firebase 설정 순서 |
| `HANDOFF.md` | 이 문서 |
| `.gitignore` | `.claude/`, `gochang_original.html` 제외 |
| `models/gochang.glb` | Blender로 만든 3D 모델 (건물 1~3단계, 랜드마크, 명소 5곳, 나무). 약 2.7MB |
| `blender/build_models.py` | 위 모델을 만드는 Blender 스크립트. 모델을 고칠 때는 이 파일을 고쳐 다시 만듭니다 |
| `lib/GLTFLoader.js` | three.js r128의 GLTFLoader 예제 파일 그대로 (glb 읽기) |

사용하는 외부 라이브러리는 모두 CDN에서 불러옵니다.
- three.js r128 (cdnjs)
- Tailwind (CDN)
- qrcodejs 1.0.0 (cdnjs)
- Firebase compat SDK 10.12.2 (gstatic). 설정값이 있을 때만 불러옵니다.
- Google Fonts: Jua, Noto Sans KR

## index.html 구조

번호는 코드 안의 큰 구역 주석입니다. 줄 번호는 바뀔 수 있으니 주석 제목으로 찾으세요.

1. **게임 데이터**
   - `GOCHANG_PLACES`: 칸 40개 중 명소 28곳
   - `CORNERS`, `PLAYER_PRESETS` (4명의 색과 동물 아바타)
   - `GOLDEN_KEYS`: 황금열쇠 15장
   - `makeQuiz`, `getBuildCost`, `getToll`
2. **소리**: `SoundFX`가 Web Audio로 소리를 직접 만듭니다. 소리 파일은 없습니다.
3. **3D 장면**: `initThree`, 보드와 칸 만들기, 카메라
4. **3D 모델**
   - 말: `createPlayerToken`
   - 건물: `createBuildingMesh` (1~4단계), 랜드마크
   - 공사 연출: `constructBuilding`. 비계와 크레인이 나오고, clipping plane으로 한 층씩 올라갑니다.
   - 학원 선생님: `createTeacher`, `teacherWalkTo`, `showTeacherBubble`. 화면 가운데에 SVG로 크게 나옵니다.
   - 배경: `buildScenery`, `animate` 루프
5. **게임 진행**
   - `gameState`, `startGame`, `startTurn`, `executeDiceRoll`, `movePlayerSteps`, `handleLanding`
   - 화면에 뜨는 창: `showGoldenKey`, `showBuyUpgradeModal`, `goToAcademy`, `showPrisonModal`, `showFestivalPicker`, `showTourPicker`
   - 차례 넘기기와 끝내기: `nextTurn`, `endGame`
6. **온라인** (아래 "온라인 구조" 참고)

### 꼭 알아야 할 함정

- 건물 공사가 끝나면 `material.clippingPlanes = []`로 설정합니다. `null`로 두면 three r128이 매 프레임 오류를 내며 화면이 멈춥니다.
- 창 크기가 0이면 카메라 값이 NaN이 됩니다. `onResize`가 이 경우를 막고 있습니다.
- 애니메이션은 화면의 그리기 주기(requestAnimationFrame)에 맞춰 돌아갑니다. 화면이 숨겨지면 `flushAnimations()`가 0.25초마다 남은 애니메이션을 바로 끝냅니다. 새 애니메이션을 만들 때는 `tween()`을 쓰거나 `pendingHops`처럼 강제로 끝낼 수 있게 만드세요. 그러지 않으면 화면이 꺼졌을 때 차례가 멈춥니다.
- **색 관리**: 3번 구역 맨 앞에서 `THREE.Color`의 `setHex`/`setStyle`/`getHex`를 바꿔, 코드에 적은 16진수 색을 화면 색(sRGB)으로 해석합니다. 렌더러는 `sRGBEncoding` + `LinearToneMapping`(노출 0.85)이고, `CanvasTexture`도 자동으로 sRGB가 됩니다.
  - 안개(`scene.fog`)와 배경색은 r128에서 색 변환 뒤에 섞이므로 `displayColor(hex)`로 넣으세요.
  - UI처럼 색을 그대로 보여야 하는 표시(링, 마커)는 `toneMapped: false`를 주세요.
- 반사광은 `createStudioEnvironment()`가 만든 환경맵(`scene.environment`)에서 옵니다. 너무 번쩍이면 그 재질의 `envMapIntensity`를 낮추세요.
- 상자는 `roundedBoxGeometry(w, h, d, 반지름)`로 모서리를 둥글게 만듭니다. 면마다 UV가 그대로라 재질 배열을 그대로 쓸 수 있습니다. `addBox`도 0.12보다 두꺼운 상자는 자동으로 살짝 둥글게 합니다.
- 학생 이름은 innerHTML에 들어갑니다. 그래서 반드시 `cleanName()`을 거쳐야 합니다 (특수문자 제거, 6글자 제한).
- 선생님이 이름을 부를 때는 `callName()`을 씁니다. 받침이 있으면 "아", 없으면 "야"를 붙입니다 (민준아, 지우야).

## Blender 3D 모델

- 게임은 시작할 때 `models/gochang.glb`를 불러옵니다 (`loadModels`). 불러오기 전이나 실패하면 코드로 만든 예전 모델을 씁니다.
- 모델 이름과 쓰이는 곳
  - `B_house`, `B_office`, `B_hotel`: 건물 1~3단계
  - `L_tower`: 4단계 기본 랜드마크
  - `L_sangha`(23), `L_ungok`(24), `L_seonunsa`(25), `L_dolmen`(26), `L_eupseong`(27): 명소 랜드마크
  - `T_pine`, `T_round`, `T_blossom`: 배경 나무
  - `K_fox`, `K_dolphin`, `K_chick`, `K_frog`: 플레이어 말 (🦊🐬🐥🐸, `TOKEN_MODELS`). 다른 아바타는 코드로 만든 말
  - `C_caveman`: 움직이는 원시인 (관절 `cm_head`, `cm_armL/R`, `cm_legL/R`)
  - `P_mermaid`(관절 `mm_armR`, `mm_fin`), `P_scallop`, `P_conch`, `P_starfish`: 바닷가
  - `P_dolmen_table`, `P_dolmen_go`, `P_fire`(관절 `fire_flame`): 고인돌 공원
  - `P_reeds`, `P_heron`: 습지
- 보드 밖 풍경은 `buildWorld`(땅·바다·습지·보리밭, 코드로 만듦)와 `placeWorldProps`(Blender 모델 배치), `animateWorld`(파도·원시인·인어·불·왜가리 움직임)에 있습니다. 위치는 `WORLD` 값(바다는 화면 위쪽 대각선 방향)으로 정하고, 나무는 `inWorldZone`으로 이 구역을 피합니다.
- 관절은 빈 노드이고 그 아래에 메시가 있습니다. 양자화된 GLB는 노드 위치에 크기 보정이 들어 있으므로, 복사한 모델의 노드 위치·크기를 덮어쓰지 말고 `rotation`만 바꾸세요.
- 재질 이름이 `OWN`이면 땅 주인의 색으로 바뀝니다. 건물마다 재질을 복사합니다 (`cloneModel`). 공사 연출이 재질에 자르기 면을 달기 때문입니다.
- 풍차 날개는 `blades`라는 이름의 따로 도는 부품입니다.
- 그림자 느낌(AO)은 Blender Cycles로 구워 정점 색에 들어 있습니다.
- 좌표: x=가로, y=위, z=바깥쪽. 건물은 가로 1.2, 깊이 0.9 안에 들어가야 합니다.

### 모델 다시 만들기

```bash
python3 -m venv bl && bl/bin/pip install bpy
bl/bin/python blender/build_models.py          # AO까지 굽기 (몇 초)
npx @gltf-transform/cli weld models/gochang.glb /tmp/w.glb
npx @gltf-transform/cli quantize /tmp/w.glb models/gochang.glb   # 4MB → 2.7MB
```

- 양자화하면 크기 보정값이 노드 변환에 들어갑니다. 그래서 `cloneModel`은 복제본의 변환을 건드리지 않고 빈 그룹으로 감쌉니다. 위치나 크기를 바꿀 때는 감싼 그룹을 바꾸세요.
- Draco 압축은 쓰지 않습니다 (해독기를 따로 불러와야 해서).

## 그래픽 설정과 실사 모드 (진행 중)

- 오른쪽 위 ⚙️ 버튼: 🐢 가볍게 / 🙂 보통 / ✨ 고급(실사). 고른 값은 `localStorage`의 `gochang-gfx`에 저장. 코드는 `gfx`, `applyGfx(level, save)`, `toggleGfxMenu`.
- 고르지 않았으면 기본은 보통 (메모리 2GB 이하·코어 2개 이하면 가볍게). 게임 시작 후 2~7초 동안 FPS를 재서 22 미만이면 자동으로 가볍게 (`startGfxProbe`, `tickGfxProbe`). 고급에서 24 미만이면 안내만 함.
- 가볍게: 그림자 끔, 화면 배율 1, 먼 나무 숨김, 꽃잎/눈 250개. 보통: 배율 1.5. 고급: 배율 2, 그림자 맵 4096.
- 고급에서만:
  - 후처리 `lib/postfx.js`(three r128 EffectComposer·RenderPass·ShaderPass·UnrealBloomPass를 하나로 묶음, 고급을 고를 때만 불러옴). 약한 블룸 + 색 보정(`GradeShader`: 대비·비네트·따뜻한 색).
  - 주의: 컴포저의 렌더 타깃을 `sRGBEncoding`으로 만들어 화면과 똑같이 그림 (하늘·안개 색이 화면 기준이라서). 감마 보정 패스는 넣지 않음.
  - 바람에 흔들리는 풀잎 60,000개와 보리 이삭 (`buildGrassField`, `windMaterial`, `WIND_U`). 계절 색도 따라감.
  - 물 잔물결 노멀맵 (`createWaterNormalTexture`, `registerWater`, `applyWaterLook`): 보드 연못, 바다, 습지.
  - 표면 결 (`DETAIL_TABLE`, `PATCH_FNS.detail`, `enableDetail`): 재질 이름(STONE, WOOD, ROOF_TILE …)으로 찾아 월드 좌표 노이즈로 얼룩·거칠기·약한 울퉁불퉁함을 넣음. UV가 없어도 됨. 코드 재질은 `userData.detailKey`로 지정.
  - 재질 셰이더 패치는 `addPatch(mat, 이름)`으로 겹쳐 씀 (`PATCH_FNS`, `runPatches`, `customProgramCacheKey`). 건물 재질을 복사하면 `reapplyPatches`로 다시 붙임 (r128은 `onBeforeCompile`을 복사하지 않음).
  - 겨울에는 풀잎을 숨김 (`updateGrassVisibility`).
- 실사 모드 남은 순서:
  - [x] 1. 그래픽 설정 + 느린 기기 자동 감지
  - [x] 2. 후처리 (블룸, 색 보정)
  - [x] 4. 흔들리는 풀·보리, 물 잔물결
  - [x] 3a. 코드로 만든 표면 결 (다운로드 없이)
  - [x] 3b. 사진 결 (CC0 Poly Haven 사진 6장 → `textures/detail_a.jpg`·`detail_b.jpg`, 흑백 결을 채널 3개에 묶음, 550KB, 고급에서만 받기)
    - 모델에 UV가 없어서 월드 좌표 삼면 투영(triplanar)으로 붙여요. 색은 원래 팔레트를 유지하고 결의 밝기·울퉁불퉁함만 더해요.
    - 재질별 설정은 index.html `DETAIL_PHOTO` (채널, 반복 크기, 색 세기, 울퉁불퉁 세기). 울퉁불퉁함은 옆 점을 직접 읽어 구해요(화면 미분은 2x2 칸으로 깨짐).
    - 다시 만들기: Poly Haven 1k Diffuse (rock_surface, fine_grained_wood, bark_brown_02 / reed_roof_04, coast_sand_01, brown_mud) → 밝기만, 큰 얼룩 빼기, 대비 맞추기 → JPG(subsampling 0, 채널 섞임 방지)
  - [x] 5. 명소 고해상도 모델 `models/gochang_hq.glb` (선운사, 고창읍성, 고인돌, 운곡습지, 상하농원), 고급에서만 불러오기
    - 만들기: `bl/bin/python blender/build_models.py --hq` → weld → quantize (일반 모델과 같은 방법). `HQ` 플래그가 켜지면 원·구가 더 매끈해지고, 둥근 수키와 줄과 막새(`roof_end_tiles`), 단청 무늬, 풍경, 삼층 석탑, 성 안 소나무·깃발, 풀포기, 갈대·연꽃, 양·꽃밭이 더해짐.
    - 게임: `loadHQModels`(고급을 고를 때만 받음), `useHQModels(on)`가 `MODELS`의 명소 모델을 바꾸고 다 지은 명소를 다시 그림. 원래 모델은 `MODELS_BASE`.
  - [x] 6. 말 캐릭터 반실사 (고급 모드: 홍채·눈 하이라이트, 여우 볼털·수염, 병아리 머리 솜털, 개구리 점무늬, 돌고래 숨구멍. 털 가닥은 가시처럼 보여 뺐어요)
  - [ ] SSAO(구석 음영)는 무거워서 보류

## 계절

- 플레이어마다 `laps`(출발을 지난 횟수)가 있고, 계절 = 파산하지 않은 플레이어 중 가장 작은 `laps` % 4 (0 봄, 1 여름, 2 가을, 3 겨울). `players`가 그대로 동기화되므로 온라인에서도 모든 기기가 같은 계절을 계산합니다 (`computeSeason`, `updateSeason`은 `syncVisuals`와 출발 통과 때 불림).
- 색 바꿀 대상은 `seasonColor(색, [봄, 여름, 가을, 겨울])`로 등록합니다. 하늘·안개는 `disp=true`(화면 색 그대로). Blender 모델 재질은 `MODEL_SEASON` 표에서 이름으로 찾습니다.
- 눈은 `snowable(재질, 양)`으로 셰이더에 끼워 넣습니다 (위를 향한 면만 하얗게). 공사 연출 때문에 건물 재질에는 쓰지 않았습니다.
- 꽃잎·낙엽·눈은 `SEASON_FX`, `buildSeasonFx`, `animateSeasonFx`(점 900개).
- 게임 시작·다시 접속 때는 바로 바뀌고(`seasonState.ready=false`), 게임 중에는 배너(`showSeasonBanner`)와 함께 몇 초에 걸쳐 바뀝니다.

## 온라인 구조

### 모드

첫 화면에서 세 가지 중 하나를 고릅니다.
- 🎲 한 기기로: 원래 방식
- 🧑‍🏫 선생님
- 🧒 학생

주소 옵션:
- `?join=1234`: 학생 화면을 열고 방 번호를 미리 채웁니다. QR이 이 주소를 담고 있습니다.
- `?local=1`: Firebase 없이 같은 컴퓨터의 여러 탭끼리 연결하는 시험 모드입니다 (`makeLocalNet`).
- `?multi=1`: Firebase를 쓰면서 탭마다 다른 사람으로 취급합니다. 실제 서버에서 시험할 때 씁니다.

### 데이터베이스 경로 (Firebase Realtime Database)

```
classes/{4자리코드}/meta              {teacher, game, phase: lobby|playing, cash, minutes, size, created}
classes/{코드}/students/{id}          {name, at}
classes/{코드}/assign/{id}            {game, rid}
classes/{코드}/rooms/{game}/{rid}     {members: [id...], state: JSON 문자열}
classes/{코드}/lobby/{game}/{초대코드3자리}  {host, size, at, members: {id: {name, at}}}  학생이 만드는 중인 방
classes/{코드}/logs/{game}/{rid}/{push키}   {t, d: JSON 문자열, by, at}
classes/{코드}/alive/{game}/{rid}/{id}      숫자 (4초마다 1씩 커짐)
classes/{코드}/proxy/{game}/{rid}           {seq, by}
```

보안 규칙 (콘솔에 게시된 내용):

```json
{"rules": {"classes": {"$code": {".read": "auth != null", ".write": "auth != null && $code.length === 4"}}}}
```

- 학생 기기는 익명 로그인을 씁니다.
- 학생 id는 Firebase uid가 아니라 기기 저장소의 `gm-id` 값입니다. `?local`이나 `?multi`에서는 탭 저장소(sessionStorage)를 씁니다.

### 동기화 방식

- **차례인 기기가 진행을 맡습니다** (`online.acting`). 이 기기는 기존 게임 코드를 그대로 실행하면서 이벤트를 `logs`에 올립니다.
  - 이벤트 종류: `dice`, `move`, `jump`, `build`, `toast`, `key`, `festival`, `teacher`, `state`, `end`
  - 이벤트는 `emit()`으로 올립니다. 상태는 `updateHUD()`가 `pushState()`를 불러 `rooms/.../state`에도 저장합니다.
- **나머지 기기는 이벤트를 차례대로 다시 보여 줍니다**: `enqueueEvent` → `applyEvent`. `state` 이벤트가 오면 `applyState()`로 결과를 덮어씁니다.
- **`state.seq`는 차례 번호입니다.**
  - `nextTurn`과 선생님의 "차례 넘기기"에서 1씩 커집니다. 더블일 때는 그대로입니다.
  - 진행 중인데 다른 기기가 seq를 바꾸면, 내 진행은 오래된 것이므로 `reloadSafe()`로 새로 고칩니다.

### 자리 비움 대신 진행 (`presence`, `watchdog`, `takeOver`)

- 각 기기는 4초마다 `alive` 값을 1씩 올립니다.
- 다른 기기는 그 값이 바뀐 시각을 자기 시계로 기록합니다. 기기끼리 시계가 달라도 문제가 없습니다.
- 차례인 친구(또는 대신 진행하던 친구)가 다음 중 하나이면, 살아 있는 멤버 중 가장 앞 번호 기기가 `proxy`를 기록하고 그 차례를 진행합니다.
  - 12초 넘게 신호가 없음 (`AWAY_MS`)
  - 90초 넘게 아무 진행이 없음 (`IDLE_MS`)
- 대신 진행할 때 창의 버튼은 1.4초마다 자동으로 누릅니다.
  - 퀴즈는 아무 보기나 고릅니다.
  - 버튼 우선순위: `#gkey-ok`, `#aq-ok`, `#modal-skip` (땅을 사지 않음), `#prison-roll`, `.fest-pick`, `.tour-pick`
  - **새 창(modal)을 추가하면 이 목록에 기본 버튼을 꼭 넣으세요.** 그렇지 않으면 대신 진행이 그 창에서 멈춥니다.
- 화면이 다시 켜지거나 인터넷이 다시 연결되면 다음 순서로 맞춥니다.
  1. 2.5초 동안 들어온 장면 이벤트는 버립니다 (`skipUntil`).
  2. `resyncFromServer()`로 서버 상태에 맞춥니다.
- 다음 경우에는 `reloadSafe()`로 새로 고친 뒤 자동으로 같은 방에 다시 들어갑니다. 15초 안에 두 번 새로 고치지는 않습니다.
  - 오류가 났을 때 (`error`, `unhandledrejection`)
  - 그래픽이 멈췄을 때 (`webglcontextlost`)

## 시험하는 법

로컬 서버를 띄웁니다. `.claude/launch.json`에는 `"game"`이라는 이름으로 등록되어 있습니다.

```powershell
python -m http.server 8765
```

1. `http://localhost:8765/?local=1` 탭에서 선생님으로 방을 만듭니다.
2. 다른 탭 2~3개에서 QR 아래 주소(`?join=코드&local=1`)를 열고 학생으로 들어갑니다.
3. 선생님 탭에서 "랜덤으로 방 나누기"를 누른 뒤 "게임 시작"을 누릅니다.
4. 자리 비움을 시험하려면 학생 탭의 개발자 콘솔에서 `stopPresence()`를 실행합니다. 화면이 꺼진 것과 같아집니다.
5. 테스트 데이터는 콘솔에서 `localStorage.removeItem('gm-localnet')`로 지웁니다.

실제 Firebase에서 시험한 방은 꼭 지워 주세요. 학생 화면의 콘솔에서 `await online.net.remove('classes/코드')`를 실행하면 됩니다. 보안 규칙 때문에 `classes` 전체 목록은 읽을 수 없습니다.

## 지금까지 한 일 (커밋 순)

1. 고창 관광 보드게임 기본: 황금열쇠, 퀴즈, 차례 배너, 고퀄리티 그래픽, 공사 연출, 학원 선생님
2. 학원 선생님을 화면 가운데에 크게 띄우고, 이름을 불러 "OO아, 공부 좀 더 해야겠어!"라고 말하게 함
3. 온라인 방: 선생님이 QR로 방을 열고, 학생을 2·3·4명씩 랜덤 배정. 학생은 각자 기기로 플레이
4. Firebase 연결: 익명 로그인, 싱가포르 데이터베이스, 보안 규칙, 승인 도메인, 깃허브 페이지
5. 자리 비움과 화면 꺼짐에도 멈추지 않게 함: 대신 진행, 화면 복귀 시 맞추기, 오류 시 자동 복구
9. 계절: 가장 늦은 주자가 출발을 지날 때마다 봄→여름→가을→겨울. 나무·잔디·보리밭·하늘·바다·햇빛 색이 천천히 바뀌고, 꽃잎·낙엽·눈이 내리며, 겨울엔 위를 향한 면에 눈이 쌓임. 화면 위에 계절 표시
8. 보드 밖 세상: 초록 평야, 청보리밭, 습지(갈대·왜가리·데크), 파도치는 바다와 모래사장(조개·불가사리·바위 위 인어), 고인돌 공원(망치질·춤·걷는 원시인, 모닥불). 말을 Blender 캐릭터(여우·돌고래·병아리·개구리)로 바꾸고 숨쉬는 움직임 추가
7. Blender 3D 모델: 곡선 처마 기와지붕(선운사, 고창읍성 문루), 돌을 쌓은 성벽, 각진 고인돌, 갈대와 데크가 있는 습지, 헛간과 풍차, 커튼월 빌딩, 발코니 호텔, 나무. AO를 정점 색으로 구움
6. 그래픽 고급화: sRGB 색 관리, 환경맵 반사, 둥근 칸·주사위·건물, 새 칸 카드 디자인(비율 맞춤), 그라데이션 하늘, 보드 그림자, 금색 테두리, 유광 플라스틱 말

10. 학생이 만드는 방과 선생님 모니터링
   - 학생 방: `lobCreate`, `lobJoin`, `lobLeave`, `lobStart`, `renderLobby`. 시작하면 rid가 `s` + 초대 코드인 방이 생김 (선생님 랜덤 방은 `r1`, `r2`...). 게임 중이거나 방을 만드는 학생은 랜덤 나누기에서 빠짐 (`busyStudent`)
   - 선생님 화면: 방별 등수·금액 `rankRoom`, 최근 소식 `watchFeeds`, 게임판 보기 `watchRoom`/`stopWatching` (myIdx = -1, 신호를 보내지 않음)
   - 시간이 다 되면 저장된 상태에 `over`가 없을 수 있어서 끝난 방은 `stateOver`로 판단
   - `?local=1`의 가짜 서버는 여러 탭이 동시에 저장하면 하나를 잃을 수 있음 (실제 Firebase는 괜찮음)

11. 실제 사이트와 Firebase에서 전체 흐름 확인 (2026-12-22, 컴퓨터 브라우저 5개): 방 만들기, QR 해독, QR·방 번호 입장, 초대 코드 방 2개 동시 진행, 이동 동기화, 게임판 보기, 새로고침 복귀, 모두 끝내기. 선생님용 안내는 `TEACHER_GUIDE.md`
   - 게임판 보기를 차례 중간에 열면 그 차례가 끝날 때 위치가 맞춰짐 (상태는 차례 끝에 저장)

12. 게임 중 나가기: `leaveGame`이 `rooms/{game}/{rid}/left/{id}`를 표시하고 `assign`을 지운 뒤 새로 엶. 나간 친구의 차례가 오면 `takeOver`를 맡은 기기가 `forfeitTurn`으로 기권 처리. 모두 나가면 마지막 사람이 `over`로 저장

13. 보드 40칸 (`BOARD_N`, `SIDE_N` 10): 변마다 명소 7칸 + 특별한 칸 2칸(3번째, 7번째, `isSpecial`)
   - 모서리: 0 출발, `JAIL` 10, `FESTIVAL` 20, `TOUR` 30
   - 황금열쇠 (`isKeyTile`): 3, 7, 17, 23, 27, 37. 칸에 도착할 때만 뽑음. 카드 종류 `go`(그 칸으로 이동)
   - 갯벌 지킴이 기금 (`showFund`): `FUND_PAY` 13에서 10만 내고 `FUND_GET` 33에서 모두 받음. 금액은 `gameState.fund`이고 온라인 상태에도 들어감
   - 저장 상태에 `board: 40`이 있음. 칸 수가 다른 예전 게임은 끝난 방으로 보고 다시 들어가지 않음
   - 새 명소 4곳(고창전통시장, 병바위, 전봉준 생가터, 미당시문학관)은 웹 검색으로 위치와 소개를 확인했고, 선생님이 그대로 쓰기로 정함

14. 땅 팔기 (`showSellModal`, `getSellPrice`): 통행료가 모자라고 현금 + 땅값 합이 통행료 이상이면 팔 땅을 고름. 판매와 납부는 한 번에 처리. 모자라면 예전처럼 파산. 자리 비운 친구는 자동 고르기(`#sell-auto`, `#sell-ok`)

15. 학생끼리 하기와 초대
   - `selfStart`: 선생님 없는 반. `meta.self: true`, `owner`. 마지막 학생이 나가면 `quitClass`가 반을 지움 (창만 닫으면 남음)
   - 초대: `classes/{코드}/invites/{받는 학생}/{초대코드}` = `{from, lat(방의 at), at, no}`. `sendInvite`, `renderInvites`, `renderFriends`
   - 방 이름: `lobby`와 `rooms/{game}/s{코드}`의 `name` (`cleanRoom`, 10글자)
   - `lobReady`: 반 정보가 오기 전에 누르면 기다림

## 남은 일과 아이디어

- [ ] 실제 휴대폰과 태블릿 여러 대로 교실에서 시험하기 (아직 컴퓨터 탭으로만 시험함)
- [ ] 한 방의 학생이 모두 자리를 비우면 진행이 멈춤 → 선생님 화면이 대신 진행하거나 자동으로 넘기기
- [ ] 선생님 화면에 자리 비운 학생 표시 (💤)
- [ ] 오래된 반 데이터 자동 정리 (예: 하루 지난 `classes/{코드}` 지우기)
- [ ] 저사양 기기용 그래픽 낮춤 옵션 (나무와 그림자 줄이기)
- [x] 끝난 게임의 결과를 선생님 화면에서 한눈에 보기 (방별 등수와 금액)
