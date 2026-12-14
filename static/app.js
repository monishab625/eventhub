// Dark / light mode button (choice is remembered in the browser)
const btn = document.getElementById('theme');
function showLabel() {
  // shows the mode you will switch TO
  btn.textContent = document.documentElement.dataset.theme === 'dark' ? '☀️ Light mode' : '🌙 Dark mode';
}
btn.onclick = () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('theme', next);
  showLabel();
};
showLabel();
// Mobile menu
document.getElementById('menu').onclick = () => document.getElementById('links').classList.toggle('open');
// Pop-up messages: click to close, or they fade after 6 seconds
document.querySelectorAll('.toast').forEach(t => {
  t.onclick = () => t.remove();
  setTimeout(() => t.remove(), 6000);
});
