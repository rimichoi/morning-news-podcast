// 화면 시험. run.zsh 가 __URL__ 을 채워 ego-browser 로 돌린다
const task = await createTaskSpace("출근길 방송 시험");
const page = task.page("p1");
const rows = [];
let stage = "준비";
const ok = (name, pass, got) => rows.push(`${pass ? "PASS" : "FAIL"} ${name} — ${JSON.stringify(got)}`);
const until = (fn, arg, ms = 30000) => page.waitForFunction(fn, arg, { timeout: ms });
const text = (sel) => page.evaluate((sel) => document.querySelector(sel)?.textContent.trim() ?? null, sel);
const audio = () => page.evaluate(() => { const a = document.getElementById("audioPlayer"); return { t: +a.currentTime.toFixed(1), d: +a.duration.toFixed(1), paused: a.paused, rate: a.playbackRate }; });
const playingRow = () => page.evaluate(() => { const r = [...document.querySelectorAll(".podcast-item.playing")]; return r.length === 1 ? +r[0].dataset.index : null; });
const row = (i) => page.evaluate((i) => {
  const li = document.querySelector(`.podcast-item[data-index="${i}"]`);
  const fill = li?.querySelector(".episode-progress-fill");
  return { width: fill ? +parseFloat(fill.style.width).toFixed(1) : null, text: li?.querySelector(".episode-progress-text")?.textContent ?? null };
}, i);
const toSec = (txt) => { const m = /^(\d+):(\d\d)/.exec(txt || ""); return m ? +m[1] * 60 + +m[2] : NaN; };
const near = (r, a) => r.width !== null && Math.abs((r.width / 100) * a.d - a.t) <= 3 && Math.abs(toSec(r.text) - a.t) <= 3;
const seek = async (t) => { await page.evaluate((t) => { const a = document.getElementById("audioPlayer"); a.currentTime = t < 0 ? a.duration + t : t; }, t); await until(() => !document.getElementById("audioPlayer").seeking); };
// 하단 고정 재생 바에 가리지 않게 가운데로 옮긴 뒤 누른다
const press = async (i) => {
  await page.evaluate((i) => document.querySelector(`.podcast-item[data-index="${i}"]`).scrollIntoView({ block: "center" }), i);
  await page.click(`.podcast-item[data-index="${i}"] .play-button`, { label: `${i}번 방송 누름` });
};
const playRow = async (i) => { await press(i); await until(() => { const a = document.getElementById("audioPlayer"); return a.duration > 0 && !a.paused && a.currentTime > 0.3; }); };
const pause = async () => { await page.click("#playPauseBtn", { label: "일시정지" }); await until(() => document.getElementById("audioPlayer").paused); };
const use = async (query = "") => { await (await fetch(`__SERVER__/use?${query}`)).text(); };
const reload = async () => { await page.reload(); await until(() => document.querySelectorAll(".podcast-item").length === 10); };
const enter = async (passphrase) => { await page.fill("#passphrase", passphrase); await page.click("#lock button", { label: "방송 열기" }); };
const wipe = async () => {
  await page.goto("__URL__");
  await page.evaluate(async () => { localStorage.clear(); for (const name of await caches.keys()) await caches.delete(name); });
  await page.reload();
  await until(() => document.getElementById("lock")?.offsetHeight > 0);
};
const fresh = async () => { await wipe(); await enter("test-pass"); await until(() => document.querySelectorAll(".podcast-item").length === 10); };
const open = async (i) => { if (!(await page.evaluate((i) => document.querySelector(`.podcast-item[data-index="${i}"]`).classList.contains("open"), i))) { await page.evaluate((i) => document.querySelector(`.podcast-item[data-index="${i}"]`).scrollIntoView({ block: "center" }), i); await page.click(`.podcast-item[data-index="${i}"] .more-button`, { label: "기사 펼치기" }); } };
const pressArticle = async (i, n) => {
  await open(i);
  await page.evaluate(([i, n]) => document.querySelectorAll(`.podcast-item[data-index="${i}"] .article-button`)[n].scrollIntoView({ block: "center" }), [i, n]);
  await page.click(`.podcast-item[data-index="${i}"] .article:nth-child(${n + 1}) .article-button`, { label: `${n + 1}번째 기사` });
};
const playsAt = async (i, t) => { await until(([i, t]) => { const a = document.getElementById("audioPlayer"); return document.querySelector(".podcast-item.playing")?.dataset.index === String(i) && !a.paused && !a.seeking && Math.abs(a.currentTime - t) < 1.5; }, [i, t], 8000).catch(() => {}); const a = await audio(); return (await playingRow()) === i && !a.paused && a.t >= t - 0.1 && a.t - t < 2.5; };
const shown = (sel) => page.evaluate((sel) => (document.querySelector(sel)?.offsetHeight ?? 0) > 0, sel);
const cached = () => page.evaluate(async () => (await (await caches.open("episodes-v1")).keys()).map((r) => r.url.split("/").pop()).sort());
const drag = async (ratio) => {
  // 재생 바는 아래에서 올라오는 동안 화면 밖에 있다
  await until(() => document.getElementById("progressBar").getBoundingClientRect().bottom < innerHeight);
  const p = await page.evaluate((r) => { const b = document.getElementById("progressBar").getBoundingClientRect(); return { x: b.left + b.width * r, y: b.top + b.height / 2 }; }, ratio);
  await page.mouse.move(p.x, p.y);
  await page.mouse.down();
  await page.mouse.up();
  await until(() => !document.getElementById("audioPlayer").seeking);
};

try {
  await page.cdp("Emulation.setDeviceMetricsOverride", { width: 375, height: 800, deviceScaleFactor: 1, mobile: true });
  await page.cdp("egoAutomated.disable");
  await page.cdp("Runtime.enable");
  await page.cdp("Log.enable");
  await page.cdp("Page.enable");
  await page.cdp("Page.addScriptToEvaluateOnNewDocument", { source: `window.handlers = {}; const set = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession); navigator.mediaSession.setActionHandler = (a, f) => { window.handlers[a] = f; set(a, f); };` });
  await use();

  stage = "암호";
  await wipe();
  ok("열쇠가 없으면 입력칸만 보인다", (await page.evaluate(() => document.querySelectorAll("#passphrase").length)) === 1 && (await page.evaluate(() => document.querySelectorAll(".podcast-item, .article").length)) === 0, await text("#lock"));
  ok("열쇠가 없으면 음성을 받지 않는다", (await page.evaluate(() => performance.getEntriesByType("resource").filter((e) => e.name.endsWith(".enc")).length)) === 0, 0);
  await page.click("#showPassphrase", { label: "암호 보기" });
  ok("암호 보기", (await page.evaluate(() => document.getElementById("passphrase").type)) === "text", null);
  await page.evaluate(() => document.getElementById("refreshBtn").click());
  await until(() => performance.getEntriesByType("resource").some((e) => e.name.endsWith(".enc")), undefined, 1500).catch(() => {});
  ok("암호 전에 새로고침해도 오류가 없다", !(await shown("#error")) && (await shown("#lock")), await text("#errorMessage"));
  await enter("wrong-pass");
  await until(() => document.getElementById("lockMessage").textContent.includes("맞지"));
  ok("틀린 암호", (await text("#lockMessage")) === "암호가 맞지 않습니다" && (await shown("#lock")), await text("#lockMessage"));
  await enter("  test-pass \t");
  await until(() => document.querySelectorAll(".podcast-item").length === 10);
  ok("앞뒤 공백이 있어도 풀린다", !(await shown("#lock")), await shown("#lock"));
  await reload();
  ok("새로 고쳐도 다시 묻지 않는다", !(await shown("#lock")), await shown("#lock"));
  const key = () => page.evaluate(() => localStorage.getItem("vault_key"));
  const oldKey = await key();
  await use("index=other-pass");
  await page.reload();
  await until(() => document.getElementById("lock").offsetHeight > 0);
  await enter("test-pass");
  await until(() => document.getElementById("lockMessage").textContent.includes("맞지"));
  ok("바뀐 암호를 틀리면 열쇠를 바꾸지 않는다", (await key()) === oldKey, (await key()) === oldKey);
  await enter("other-pass");
  await until(() => document.querySelectorAll(".podcast-item").length === 10);
  ok("새 암호로 풀린다", (await key()) !== oldKey, true);
  await use();

  stage = "첫 화면";
  await fresh();
  ok("탭이 없다", (await page.evaluate(() => document.querySelectorAll(".tab, .tabs").length)) === 0, await page.evaluate(() => document.querySelectorAll(".tab").length));
  ok("처음 배속은 1x", (await text("#speedBtn")) === "1x", await text("#speedBtn"));

  stage = "재생";
  await playRow(1);
  ok("누른 방송이 재생된다", (await playingRow()) === 1, await playingRow());
  await pause();
  ok("일시정지", (await audio()).paused, await audio());
  await page.click("#playPauseBtn", { label: "재생" });
  await until(() => !document.getElementById("audioPlayer").paused);
  const t0 = (await audio()).t;
  await page.click("#fwd15Btn", { label: "15초 앞으로" });
  const t1 = (await audio()).t;
  await page.click("#back15Btn", { label: "15초 뒤로" });
  const t2 = (await audio()).t;
  ok("15초 앞뒤", Math.abs(t1 - t0 - 15) <= 2 && Math.abs(t1 - t2 - 15) <= 2, [t0, t1, t2]);
  await drag(0.5);
  const mid = await audio();
  ok("진행바 가운데로 이동", Math.abs(mid.t / mid.d - 0.5) <= 0.03, mid);

  stage = "배속";
  const s0 = await text("#speedBtn");
  await page.click("#speedBtn", { label: "배속 변경" });
  const s1 = await text("#speedBtn");
  ok("배속 변경", s0 !== s1 && parseFloat(s1) === (await audio()).rate, [s0, s1, (await audio()).rate]);

  stage = "날짜 이동";
  await page.click("#nextBtn", { label: "다음 날짜" });
  await until(() => document.querySelector(".podcast-item.playing")?.dataset.index === "0" && document.getElementById("audioPlayer").currentTime > 0.3);
  await page.click("#prevBtn", { label: "이전 날짜" });
  await until(() => document.querySelector(".podcast-item.playing")?.dataset.index === "1" && document.getElementById("audioPlayer").currentTime > 0.3);
  ok("다음·이전 날짜", (await playingRow()) === 1, await playingRow());

  stage = "이어듣기";
  await drag(0.5);
  await pause();
  const saved = await audio();
  ok("일시정지 직후 막대가 멈춘 위치", near(await row(1), saved), { saved, row: await row(1) });
  await reload();
  ok("새로고침 뒤 같은 위치", near(await row(1), saved), await row(1));
  ok("배속 유지", (await text("#speedBtn")) === s1, await text("#speedBtn"));
  await playRow(1);
  await until(() => document.getElementById("audioPlayer").currentTime > 1);
  const resumed = await audio();
  ok("멈춘 위치에서 이어진다", Math.abs(resumed.t - saved.t) <= 5, { saved, resumed });

  stage = "재생 중 막대";
  await fresh();
  await playRow(1);
  await until(() => document.getElementById("audioPlayer").currentTime > 7, undefined, 40000);
  const p1 = await row(1);
  await until(() => document.getElementById("audioPlayer").currentTime > 14, undefined, 40000);
  const p2 = await row(1);
  const a1 = await audio();
  // 5초마다 저장하므로 막대는 최대 6초 뒤처진다
  ok("재생 중 막대가 늘어난다", toSec(p2.text) > toSec(p1.text) && a1.t - toSec(p2.text) <= 6, { p1, p2, a1 });

  stage = "방송 전환";
  await playRow(2);
  await seek(120);
  const a3 = await audio();
  await playRow(3);
  ok("다른 방송으로 넘겨도 앞 방송 막대가 남는다", near(await row(2), a3), { a3, row: await row(2) });
  await seek(200);
  await press(3);
  await until(() => document.getElementById("audioPlayer").paused);
  ok("재생 중인 방송을 다시 누르면 멈춘다", near(await row(3), await audio()), { a: await audio(), row: await row(3) });

  stage = "다 들음";
  await playRow(5);
  await seek(-20);
  await pause();
  const left20 = await row(5);
  ok("남은 20초에서 멈추면 시간 표시", left20.text !== "다 들음" && near(left20, await audio()), left20);
  await seek(-2);
  await until(() => document.querySelector('.podcast-item[data-index="5"] .episode-progress-text')?.textContent === "다 들음", undefined, 3000).catch(() => {});
  const left2 = await row(5);
  ok("남은 2초에서 멈추면 다 들음", left2.width === 100 && left2.text === "다 들음", left2);
  await press(5);
  await until(() => !document.getElementById("audioPlayer").paused);
  ok("다 들은 방송을 다시 누르면 처음부터", (await audio()).t < 5, await audio());
  await playRow(6);
  await seek(-2);
  await until(() => document.querySelector(".podcast-item.playing")?.dataset.index === "5");
  ok("끝까지 들으면 다 들음, 더 최신 방송으로 넘어간다", (await row(6)).text === "다 들음", await row(6));
  await pause();
  await playRow(0);
  await seek(-2);
  await until(() => document.getElementById("audioPlayer").ended);
  await reload();
  ok("맨 위 방송을 끝까지 들어도 다 들음", (await row(0)).text === "다 들음", await row(0));

  stage = "저장값";
  const ids = await page.evaluate(() => [...document.querySelectorAll(".podcast-item")].map((li) => li.dataset.id));
  await page.evaluate((ids) => {
    const put = (key, currentTime, duration) => localStorage.setItem(key, JSON.stringify({ currentTime, duration, timestamp: 1 }));
    put(`progress_${ids[7]}`, 600, 1200);
    put(`progress_${ids[8]}`, 5, 0);
    put(`progress_${ids[4]}`, 2, 300);
    put(`progress_mbc-sisun_${ids[9]}`, 600, 1200);
  }, ids);
  await reload();
  const half = await row(7);
  ok("저장값 50%", half.width === 50 && half.text === "10:00 / 20:00", half);
  ok("길이 0 저장값은 막대 없음", (await row(8)).width === null, await row(8));
  ok("라디오 때 저장값은 막대 없음", (await row(9)).width === null, await row(9));
  await playRow(4);
  ok("2초 저장값은 처음부터", (await audio()).t < 2, await audio());
  await seek(10);
  await pause();
  await page.click("#back15Btn", { label: "멈춘 채 15초 뒤로" });
  await until(() => !document.getElementById("audioPlayer").seeking);
  await reload();
  ok("0초로 되감으면 예전 위치가 남지 않는다", !(await row(4)).width, await row(4));

  stage = "기사 목록";
  await fresh();
  const list = await page.evaluate(() => { const li = document.querySelector(".podcast-item"); return { id: li.dataset.id, open: li.classList.contains("open"), others: document.querySelectorAll(".podcast-item.open").length, rows: [...li.querySelectorAll(".article")].map((a) => [a.querySelector(".article-button").textContent.trim(), a.querySelector(".article-source").textContent.trim(), a.querySelector("a").href]) }; });
  ok("최신 방송만 펼쳐 있다", list.open && list.others === 1, list.others);
  ok("제목, 출처, 원문 링크", list.rows.length === 5 && list.rows.every(([t, s, u], n) => t === `${list.id} 기사 ${n + 1}` && s === (n === 4 ? "ZDNet 코리아" : n === 3 ? "SBS 단독 확인" : "SBS") && u === `https://example.com/${list.id}/${n + 1}`), list.rows);
  await use("index=quote");
  await page.click("#refreshBtn", { label: "새로고침" });
  await until(() => !document.querySelector(".article-link").href.endsWith("/1"));
  ok("주소의 큰따옴표가 링크를 벗어나지 않는다", (await page.evaluate(() => document.querySelector(".article-link").getAttribute("onclick"))) === null, await page.evaluate(() => document.querySelector(".article-link").getAttributeNames()));
  await use();
  await pressArticle(0, 2);
  ok("멈춘 상태에서 3번째 기사", await playsAt(0, 120), await audio());
  await pressArticle(0, 3);
  ok("재생 중인 방송의 4번째 기사", await playsAt(0, 180), await audio());
  ok("재생 바에 듣는 기사가 보인다", (await text("#currentProgram")) === `${list.id} 기사 4` && (await text("#currentDate")).endsWith("4/5") && (await page.evaluate(() => navigator.mediaSession.metadata.title)) === `${list.id} 기사 4`, [await text("#currentProgram"), await text("#currentDate")]);
  await pressArticle(4, 1);
  ok("다른 방송의 2번째 기사", await playsAt(4, 60), await audio());

  stage = "기사 이동";
  const jump = async (from, sel) => { await seek(from); await page.click(sel, { label: "기사 이동" }); await until(() => !document.getElementById("audioPlayer").seeking); return (await audio()).t; };
  const at = (t, want) => t >= want - 0.1 && t - want < 1.5;
  const moves = [[130, "#nextArticleBtn", 180], [130, "#prevArticleBtn", 120], [121, "#prevArticleBtn", 60], [20, "#prevArticleBtn", 0], [1, "#prevArticleBtn", 0], [250, "#nextArticleBtn", 250]];
  for (const [from, sel, want] of moves) { const t = await jump(from, sel); ok(`${from}초에서 ${sel}`, at(t, want), t); }
  await seek(130);
  await page.evaluate(() => window.handlers.nexttrack());
  ok("잠금화면 다음은 다음 기사", at((await audio()).t, 180), await audio());
  await seek(130);
  await page.evaluate(() => window.handlers.previoustrack());
  ok("잠금화면 이전은 기사 처음", at((await audio()).t, 120), await audio());

  stage = "날짜 이동 끝";
  const dis = () => page.evaluate(() => [document.getElementById("prevBtn").disabled, document.getElementById("nextBtn").disabled]);
  ok("가운데 방송은 둘 다 눌린다", (await dis()).join() === "false,false", await dis());
  await playRow(0);
  ok("최신 방송은 다음 날짜가 꺼진다", (await dis()).join() === "false,true", await dis());
  await playRow(9);
  ok("가장 오래된 방송은 이전 날짜가 꺼진다", (await dis()).join() === "true,false", await dis());

  stage = "버튼 폭";
  for (const [width, min] of [[375, 44], [360, 40]]) {
    await page.cdp("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 1, mobile: true });
    const b = await page.evaluate(() => { const r = [...document.querySelectorAll(".playback-controls button")].map((x) => x.getBoundingClientRect()); return { widths: r.map((x) => x.width), lines: new Set(r.map((x) => Math.round(x.top + x.height / 2))).size, over: document.documentElement.scrollWidth - innerWidth }; });
    ok(`${width}px 에 버튼 7개`, b.widths.length === 7 && b.lines === 1 && b.over <= 0 && Math.min(...b.widths) >= min, b);
  }
  await page.cdp("Emulation.setDeviceMetricsOverride", { width: 375, height: 800, deviceScaleFactor: 1, mobile: true });

  stage = "새로고침 중 목록 변경";
  const todayRow = (await row(0)).text;
  await use("index=without-today");
  await page.click("#refreshBtn", { label: "새로고침" });
  await until(() => document.querySelectorAll(".podcast-item").length === 9);
  ok("오늘 방송이 없으면 알린다", (await text("#notice")) === ([0, 6].includes(new Date().getDay()) ? "주말에는 방송이 없습니다" : "오늘 방송이 없습니다") && (await shown("#notice")), await text("#notice"));
  await playRow(0);
  await seek(100);
  const yesterday = await page.evaluate(() => document.querySelector(".podcast-item.playing").dataset.id);
  await use();
  await page.click("#refreshBtn", { label: "새로고침" });
  await until(() => document.querySelectorAll(".podcast-item").length === 10);
  await pause();
  ok("새 방송이 끼어들어도 듣던 방송에 저장한다", (await playingRow()) === 1 && near(await row(1), await audio()) && (await row(0)).text === todayRow, [await playingRow(), await row(1), await row(0)]);
  const saysToday = await page.evaluate(() => { const d = new Date(); return document.querySelector(".podcast-item").dataset.id === `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; });
  ok("오늘 방송이 있으면 알림이 없다", (await shown("#notice")) === !saysToday, yesterday);
  await playRow(6);
  await use("index=newest-three");
  await page.click("#refreshBtn", { label: "새로고침" });
  await until(() => document.querySelectorAll(".podcast-item").length === 3);
  const g0 = (await audio()).t;
  await until((t) => document.getElementById("audioPlayer").currentTime > t + 1, g0);
  ok("목록에서 밀려나도 계속 재생된다", (await dis()).join() === "true,true" && !(await audio()).paused, await dis());
  ok("목록에서 빠진 음성은 지운다", (await cached()).filter((n) => n !== "index.enc").length <= 3 && (await cached()).includes("index.enc"), await cached());
  await use();

  stage = "늦게 받은 음성";
  await fresh();
  await until(async () => (await (await caches.open("episodes-v1")).keys()).length === 2);
  await use("slow=2");
  await press(7);
  await page.click("#playPauseBtn", { label: "받는 중에 재생" });
  ok("받는 중에 재생을 눌러도 오류가 없다", !(await shown("#error")), await text("#errorMessage"));
  await until(() => { const a = document.getElementById("audioPlayer"); return !a.paused && a.currentTime > 0.3; });
  ok("받은 뒤 저절로 재생된다", (await playingRow()) === 7, await playingRow());
  await press(5);
  await press(6);
  await until(() => { const a = document.getElementById("audioPlayer"); return !a.paused && a.currentTime > 3; });
  ok("나중에 누른 방송만 재생된다", (await playingRow()) === 6 && (await row(5)).width === null, [await playingRow(), await row(5)]);
  await use();
  while ((await audio()).rate !== 1.5) await page.click("#speedBtn", { label: "배속 변경" });
  await page.evaluate(() => { const play = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { HTMLMediaElement.prototype.play = play; return Promise.reject(new DOMException("막힘", "NotAllowedError")); }; });
  await press(4);
  await until(() => document.getElementById("audioPlayer").readyState >= 2 && !document.getElementById("playPauseBtn").classList.contains("buffering"));
  ok("재생이 막히면 재생 버튼이 보인다", !(await shown("#error")) && (await page.evaluate(() => document.getElementById("playPauseBtn").getAttribute("aria-label"))) === "재생", await text("#errorMessage"));
  await page.click("#playPauseBtn", { label: "재생" });
  await until(() => !document.getElementById("audioPlayer").paused && document.getElementById("audioPlayer").currentTime > 0.3);
  ok("한 번 더 누르면 재생된다", (await playingRow()) === 4, await playingRow());
  ok("막힌 뒤에도 배속이 맞다", (await audio()).rate === 1.5, await audio());
  await use("down=1");
  await press(8);
  await until(() => document.getElementById("error").offsetHeight > 0);
  await use();
  await page.click("#errorRetry", { label: "다시 시도" });
  await until(() => !document.getElementById("audioPlayer").paused && document.getElementById("audioPlayer").currentTime > 0.3);
  ok("받지 못하면 다시 시도로 재생된다", (await playingRow()) === 8 && !(await shown("#error")), await playingRow());

  await use("down=1");
  await press(9);
  await until(() => document.getElementById("error").offsetHeight > 0);
  await use();
  await page.click("#playPauseBtn", { label: "재생" });
  await until(() => !document.getElementById("audioPlayer").paused && document.getElementById("audioPlayer").currentTime > 0.3, undefined, 5000).catch(() => {});
  ok("받지 못한 뒤 재생 버튼을 눌러도 재생된다", (await audio()).t > 0.3, await audio());

  stage = "오프라인";
  const offline = async (name) => {
    await until(() => navigator.serviceWorker.controller?.state === "activated");
    await until(async () => (await (await caches.open("episodes-v1")).keys()).length >= 2);
    await use("down=1");
    await page.reload();
    await until(() => document.querySelectorAll(".podcast-item").length === 10, undefined, 10000).catch(() => {});
    await playRow(0).catch(() => {});
    ok(name, (await audio()).t > 0.3, await audio());
    await use();
  };
  await fresh();
  const spoil = (i) => page.evaluate(async (i) => { const c = await caches.open("episodes-v1"); const file = document.querySelector(`.podcast-item[data-index="${i}"]`).dataset.id + ".enc"; const base = (await c.keys())[0].url.replace(/[^/]+$/, ""); await c.put(base + file, new Response("깨진 음성입니다 깨진 음성입니다")); }, i);
  await spoil(3);
  await playRow(3).catch(() => {});
  ok("받아 둔 음성이 깨졌으면 다시 받는다", (await audio()).t > 0.3, await text("#errorMessage"));
  await page.evaluate(() => { window.put = Cache.prototype.put; Cache.prototype.put = () => Promise.reject(new DOMException("꽉 참", "QuotaExceededError")); });
  await playRow(4).catch(() => {});
  ok("저장할 자리가 없어도 재생된다", (await playingRow()) === 4 && (await audio()).t > 0.3, await text("#errorMessage"));
  await page.evaluate(() => { Cache.prototype.put = window.put; });
  await use("index=broken");
  await page.click("#refreshBtn", { label: "새로고침" });
  await until(() => !document.getElementById("loading").classList.contains("active"));
  ok("깨진 목록을 받으면 받아 둔 목록을 쓴다", (await page.evaluate(() => document.querySelectorAll(".podcast-item").length)) === 10 && !(await shown("#error")), await text("#errorMessage"));
  await use();
  await fresh();
  await offline("첫 방문 뒤 끊겨도 받아 둔 방송이 재생된다");
  await page.reload();
  await page.evaluate(async () => { for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister(); await caches.open("morning-news-old"); });
  await page.reload();
  await until(async () => !(await caches.keys()).includes("morning-news-old"));
  ok("앱을 새로 설치해도 방송은 남는다", (await cached()).length >= 2, await cached());
  await offline("업데이트 뒤 끊겨도 받아 둔 방송이 재생된다");

  stage = "테마";
  await page.click("#themeBtn", { label: "테마 전환" });
  const th = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  await reload();
  ok("테마 유지", !!th && th === (await page.evaluate(() => document.documentElement.getAttribute("data-theme"))), th);

  // 일부러 끊은 요청은 브라우저와 앱이 콘솔에 남긴다
  const errs = (await page.events())
    .filter((e) => e.method === "Runtime.exceptionThrown" || (e.method === "Runtime.consoleAPICalled" && e.params?.type === "error") || (e.method === "Log.entryAdded" && e.params?.entry?.level === "error"))
    .map((e) => e.params?.exceptionDetails?.exception?.description || e.params?.entry?.text || JSON.stringify(e.params?.args?.map((x) => x.value ?? x.description)));
  const unexpected = errs.filter((e) => !/ERR_EMPTY_RESPONSE|ERR_CONNECTION|Failed to fetch|ERR_FAILED/.test(e));
  ok("콘솔 오류 없음", unexpected.length === 0, unexpected.slice(0, 5));
  await page.evaluate(() => localStorage.clear());
  await use();
} catch (e) { rows.push(`ERROR ${stage} — ${e.message.split("\n")[0]}`); }
console.log(rows.join("\n"));
