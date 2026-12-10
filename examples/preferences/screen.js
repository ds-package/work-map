const theme = document.querySelector("#theme");
theme.value = loadTheme();
document.documentElement.dataset.theme = theme.value;
theme.addEventListener("change", () => {
  applyTheme(theme.value);
});

const paths = document.querySelector("#paths");
if (location.pathname.endsWith("/app/")) {
  paths.hidden = false;
  if (location.search === "?reopened") {
    document.querySelector("#trace").href = "../read/";
    document.querySelector("#trace").textContent = "See the line read on reopen";
  }
  theme.addEventListener("change", () => {
    document.querySelector("#trace").href = "../";
    document.querySelector("#trace").textContent = "See where the theme you just changed is saved";
  });
}
