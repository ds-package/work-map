function loadTheme() {
  return localStorage.getItem("example.theme") === "dark" ? "dark" : "light";
}

function saveTheme(value) {
  localStorage.setItem("example.theme", value);
}
