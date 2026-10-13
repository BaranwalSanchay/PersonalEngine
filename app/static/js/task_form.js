document.querySelectorAll('.tag-tile').forEach((tile) => {
  const checkbox = tile.querySelector('input[type="checkbox"]');
  tile.querySelector('.tag-remove').addEventListener('click', (event) => {
    event.preventDefault();
    event.stopPropagation();
    checkbox.checked = false;
    tile.classList.remove('selected');
  });
  checkbox.addEventListener('change', () => {
    tile.classList.toggle('selected', checkbox.checked);
  });
});
