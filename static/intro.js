// loading circle -> ring animation -> dashboard; and the simulation button
(async () => {
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const box = document.getElementById("intro"), btn = document.getElementById("simbtn");
  const ready = async () => {
    for (;;) {
      try { if ((await fetch("/api/geo")).ok) return; } catch {}
      await wait(1500);
    }
  };
  await Promise.all([ready(), wait(1200)]);
  box.classList.add("play");
  await wait(1900);
  box.classList.add("done");
  await wait(400);
  box.remove();

  let run = 0;
  btn.onclick = async () => {
    const mine = btn.classList.toggle("on") ? ++run : (++run, 0);
    btn.textContent = mine ? "■ Stop simulation" : "▶ Start live simulation";
    while (mine && mine === run) {
      if (!document.hidden) try { await fetch("/api/sim", { method: "POST" }); } catch {}
      await wait(1000);
    }
  };
})();
