function applyTheme(value) {
  document.documentElement.dataset.theme = value;
  saveTheme(value);
}
