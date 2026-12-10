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
    document.querySelector("#trace").textContent = "다시 열 때 읽은 줄 보기";
  }
  theme.addEventListener("change", () => {
    document.querySelector("#trace").href = "../";
    document.querySelector("#trace").textContent = "방금 바꾼 테마의 저장 경로 보기";
  });
}
