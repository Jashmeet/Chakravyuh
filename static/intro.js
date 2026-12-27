// ring animation -> dashboard; then the live simulation
(async () => {
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const box = document.getElementById("intro");
  const ready = async () => {
    for (;;) {
      try { if ((await fetch("/api/geo")).ok) return; } catch {}
      await wait(1500);
    }
  };
  await Promise.all([ready(), wait(1900)]);
  box.classList.add("done");
  await wait(400);
  box.remove();

  for (;;) {  // fake payments run by themselves while the page is visible
    if (!document.hidden) try { await fetch("/api/sim", { method: "POST" }); } catch {}
    await wait(1000);
  }
})();
