// Runs before the page paints so a saved light setting does not flash dark.
try { if (localStorage.getItem("pubs-theme") === "light") document.documentElement.dataset.theme = "light"; } catch (e) { /* storage is off */ }
