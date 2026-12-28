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
const reload = async () => { await page.reload(); await until(() => document.querySelectorAll(".podcast-item").length === 10); };
const fresh = async () => { await page.goto("__URL__"); await page.evaluate(() => localStorage.clear()); await reload(); };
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
  const ids = await page.evaluate(async () => (await (await fetch("dev/index.json")).json()).episodes.map((e) => e.id));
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

  stage = "테마";
  await page.click("#themeBtn", { label: "테마 전환" });
  const th = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  await reload();
  ok("테마 유지", !!th && th === (await page.evaluate(() => document.documentElement.getAttribute("data-theme"))), th);

  const errs = (await page.events())
    .filter((e) => e.method === "Runtime.exceptionThrown" || (e.method === "Runtime.consoleAPICalled" && e.params?.type === "error") || (e.method === "Log.entryAdded" && e.params?.entry?.level === "error"))
    .map((e) => e.params?.exceptionDetails?.exception?.description || e.params?.entry?.text || JSON.stringify(e.params?.args?.map((x) => x.value)));
  ok("콘솔 오류 없음", errs.length === 0, errs.slice(0, 5));
  await page.evaluate(() => localStorage.clear());
} catch (e) { rows.push(`ERROR ${stage} — ${e.message.split("\n")[0]}`); }
console.log(rows.join("\n"));
