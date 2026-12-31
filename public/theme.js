const root = document.documentElement;
const scheme = matchMedia("(prefers-color-scheme: light)");
function applyTheme() {
  let selected;
  try { selected = localStorage.getItem("batchrift-theme"); } catch {}
  root.dataset.theme = selected || (scheme.matches ? "light" : "dark");
}
applyTheme();
scheme.addEventListener("change", applyTheme);
document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("#theme");
  toggle.onclick = () => {
    root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem("batchrift-theme", root.dataset.theme); } catch {}
  };
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") document.querySelectorAll("details[open]").forEach(d => { d.open=false; });
  });
});
