// Search and topic filter. Without this script the page still shows every publication and post.
"use strict";
const search = document.getElementById("search");
const topic = document.getElementById("topic");
const found = document.getElementById("found");
const cards = [...document.querySelectorAll(".card")];
const plain = text => text.toLowerCase().replaceAll("\u2019", "'").trim();

function filter() {
  const term = plain(search.value);
  let shown = 0;
  for (const card of cards) {
    const posts = [...card.querySelectorAll(".post")];
    const named = plain(card.querySelector("h2").textContent).includes(term);
    let hits = 0;
    for (const post of posts) {
      post.hidden = !named && !plain(post.querySelector("span").textContent).includes(term);
      if (!post.hidden) hits++;
    }
    card.hidden = Boolean(topic.value && card.dataset.topic !== topic.value) || (!named && !hits);
    if (!card.hidden) shown++;
  }
  found.textContent = term || topic.value ? shown + (shown === 1 ? " publication" : " publications") : "";
}

search.addEventListener("input", filter);
topic.addEventListener("change", filter);
document.querySelector(".tools").hidden = false;
filter(); // a reload can keep the old search
