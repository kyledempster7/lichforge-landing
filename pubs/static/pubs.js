(() => {
  "use strict";
  const root = document.documentElement, api = root.dataset.api || "";
  const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];

  const theme = $("#theme");
  const showTheme = () => { const light = root.dataset.theme === "light"; theme.textContent = light ? "Dark" : "Light"; theme.setAttribute("aria-pressed", String(light)); };
  theme.addEventListener("click", () => {
    if (root.dataset.theme === "light") delete root.dataset.theme; else root.dataset.theme = "light";
    try { localStorage.setItem("pubs-theme", root.dataset.theme || "dark"); } catch (e) { /* storage is off */ }
    showTheme();
  });
  showTheme();

  let category = "";
  $$("[data-cat]").forEach((chip) => chip.addEventListener("click", () => {
    category = chip.dataset.cat;
    $$("[data-cat]").forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
    $$(".card[data-category], .entry[data-category]").forEach((el) => { el.hidden = Boolean(category) && el.dataset.category !== category; });
    if ($("#q") && $("#q").value.trim()) run();
  }));

  const form = $("[data-search]"), box = $("#results");
  let timer, turn = 0;
  async function run() {
    const q = $("#q").value.trim(), mine = ++turn;
    if (!q) { box.hidden = true; return; }
    const note = $(".note", box), list = $(".hits", box);
    box.hidden = false; note.textContent = "Searching…";
    try {
      const r = await fetch(`${api}/api/pubs/search?` + new URLSearchParams({ q, category, brand: form.dataset.brand || "" }));
      const data = await r.json();
      if (mine !== turn) return;
      if (!r.ok) throw new Error(data.error);
      list.replaceChildren(...data.results.map((p) => {
        const li = document.createElement("li"), a = document.createElement("a"), s = document.createElement("span");
        a.href = p.u; a.textContent = p.t; s.textContent = `${p.s ? p.s + " " : ""}(${p.d})`;
        li.append(a, s); return li;
      }));
      note.textContent = data.results.length ? "" : `Nothing matches "${q}".`;
    } catch (e) { if (mine === turn) { list.replaceChildren(); note.textContent = "Search is not answering. Try again in a minute."; } }
  }
  if (form) {
    form.addEventListener("submit", (e) => { e.preventDefault(); run(); });
    $("#q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 180); });
  }

  $$("[data-subscribe]").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const note = $(".note", f), button = $("button", f);
    if (!f.email.value.trim() || !f.email.checkValidity()) { note.textContent = "Enter an email address, like name@example.com."; f.email.focus(); return; }
    button.disabled = true; note.textContent = "";
    try {
      const r = await fetch(`${api}/api/pubs/subscribe`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ email: f.email.value.trim(), scope: f.dataset.scope, website: f.website.value }) });
      const data = await r.json();
      note.textContent = r.ok ? "You are on the list." : data.error;
      if (r.ok) f.email.value = "";
    } catch (err) { note.textContent = "That did not go through. Check your connection and try again."; }
    button.disabled = false;
  }));

  const clock = (t) => { t = Math.floor(t || 0); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = String(t % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`; };
  $$("[data-player]").forEach((box) => {
    const a = $("audio", box), play = $(".play", box), seek = $(".seek", box), time = $(".time", box), speed = $(".speed", box), speeds = [1, 1.25, 1.5, 2];
    a.controls = false; $(".controls", box).hidden = false;
    const total = () => Number.isFinite(a.duration) ? a.duration : Number(seek.max);
    const draw = () => { time.textContent = `${clock(a.currentTime)} / ${clock(total())}`; if (document.activeElement !== seek || !a.paused) seek.value = a.currentTime; seek.setAttribute("aria-valuetext", clock(a.currentTime)); };
    a.addEventListener("loadedmetadata", () => { seek.max = Math.floor(total()); draw(); });
    ["timeupdate", "seeked"].forEach((n) => a.addEventListener(n, draw));
    ["play", "pause", "ended"].forEach((n) => a.addEventListener(n, () => { play.textContent = a.paused ? "▶" : "❚❚"; play.setAttribute("aria-label", a.paused ? "Play" : "Pause"); }));
    a.addEventListener("error", () => { time.textContent = "The audio did not load. Try the download."; });
    play.addEventListener("click", () => a.paused ? a.play().catch(() => {}) : a.pause());
    seek.addEventListener("input", () => { a.currentTime = Number(seek.value); });
    speed.addEventListener("click", () => { a.playbackRate = speeds[(speeds.indexOf(a.playbackRate) + 1) % speeds.length]; speed.textContent = `${a.playbackRate}x`; speed.setAttribute("aria-label", `Playback speed ${a.playbackRate}x`); });
  });

  const engage = $(".engage");
  if (engage) {
    const post = engage.dataset.post, like = $(".like", engage), options = $$("[data-option]", engage), fault = $(".fault", engage);
    const keep = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* storage is off */ } return null; };
    let voter = keep("pubs-voter");
    if (!voter) { voter = crypto.randomUUID(); keep("pubs-voter", voter); }
    let choice = keep(`pubs-vote:${post}`), liked = keep(`pubs-like:${post}`) === "1";
    const draw = (d) => {
      $("b", like).textContent = d.likes; like.setAttribute("aria-pressed", String(liked));
      if (!d.votes || !options.length || d.poll !== engage.dataset.poll) return;
      const sum = d.votes.reduce((a, b) => a + b, 0);
      $(".total", engage).textContent = `${sum} ${sum === 1 ? "vote" : "votes"}`;
      if (choice === null) return;
      options.forEach((o, i) => { const pc = sum ? Math.round(100 * d.votes[i] / sum) : 0; $("b", o).textContent = `${pc}%`; o.style.setProperty("--share", `${pc}%`); o.disabled = true; o.setAttribute("aria-pressed", String(i === Number(choice))); });
    };
    const send = async (path, body) => {
      fault.textContent = "";
      try {
        const r = await fetch(`${api}/api/pubs/${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ post, voter, ...body }) });
        const d = await r.json();
        if (r.ok) return d;
        fault.textContent = d.error;
      } catch (e) { fault.textContent = "That did not go through. Try again in a minute."; }
      return null;
    };
    options.forEach((o) => o.addEventListener("click", async () => { const d = await send("poll/vote", { option: Number(o.dataset.option), poll: engage.dataset.poll }); if (d) { choice = String(d.choice); keep(`pubs-vote:${post}`, choice); draw(d); } }));
    like.addEventListener("click", async () => { const d = await send("react", { on: !liked }); if (d) { liked = d.liked; keep(`pubs-like:${post}`, liked ? "1" : "0"); draw(d); } });
    fetch(`${api}/api/pubs/engagement?` + new URLSearchParams({ post })).then((r) => r.ok ? r.json() : null).then((d) => d && draw(d)).catch(() => {});
  }

  // Comments are other people's words: they only ever go in through textContent.
  const talk = $("[data-talk]");
  if (talk) {
    const { brand, slug } = talk.dataset, count = $(".count", talk), said = $(".said", talk), f = $("form", talk), answer = $(".answer", talk), button = $("button", f);
    const { who, text, website } = f.elements;
    let load = 0;
    const line = (d) => {
      const li = document.createElement("li"), by = document.createElement("p"), name = document.createElement("strong"), at = document.createElement("time"), body = document.createElement("p");
      const day = new Date(d.at);
      name.textContent = d.name; at.dateTime = d.at; at.textContent = day.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
      body.className = "words"; body.textContent = d.body;
      by.append(name, " ", at); li.append(by, body); return li;
    };
    const show = async () => {
      const mine = ++load;
      try {
        const r = await fetch(`${api}/api/pubs/comments?` + new URLSearchParams({ brand, slug }));
        if (!r.ok) throw new Error(r.status);
        const d = await r.json();
        if (mine !== load) return;
        said.replaceChildren(...d.comments.map(line));
        count.textContent = !d.count ? "No comments yet." : d.count > d.comments.length ? `The newest ${d.comments.length} of ${d.count} comments` : `${d.count} ${d.count === 1 ? "comment" : "comments"}`;
      } catch (e) { if (mine === load) count.textContent = "The comments did not load. Try again in a minute."; }
    };
    f.hidden = false;
    show();
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!text.value.trim()) { answer.textContent = "Write a comment first."; text.focus(); return; }
      button.disabled = true; answer.textContent = "";
      try {
        const r = await fetch(`${api}/api/pubs/comments`, { method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ brand, slug, name: who.value, body: text.value, website: website.value }) });
        const d = await r.json();
        if (r.ok) { text.value = ""; await show(); }
        answer.textContent = r.ok ? "Your comment is up." : d.error || "That did not go through. Try again in a minute.";
      } catch (err) { answer.textContent = "That did not go through. Your text is still here, so try again in a minute."; }
      button.disabled = false;
    });
  }

  const view = $("#lightbox");
  if (view) {
    $$("[data-zoom]").forEach((link) => link.addEventListener("click", (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      const img = $("img", link);
      $("img", view).src = link.href; $("img", view).alt = img.alt;
      $("p", view).textContent = $("figcaption", link.parentElement).textContent.trim();
      view.showModal();
    }));
    view.addEventListener("click", (e) => { if (e.target.tagName !== "P") view.close(); });
  }
})();
