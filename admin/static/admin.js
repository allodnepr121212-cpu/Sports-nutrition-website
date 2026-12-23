/* Форма товару: рядки варіантів і попередній перегляд фото */
(() => {
  const body = document.querySelector("#variants");
  const template = document.querySelector("#variantTemplate");
  let counter = Date.now(); // унікальний ключ для кожного нового рядка

  // Останній варіант прибрати не можна: товар без ціни продавати нічим
  const refresh = () => {
    const buttons = body.querySelectorAll("[data-remove]");
    buttons.forEach((b) => (b.disabled = buttons.length === 1));
    if (!body.querySelector("[name=v_default]:checked")) body.querySelector("[name=v_default]").checked = true;
  };

  document.querySelector("#addVariant").addEventListener("click", () => {
    const row = template.content.firstElementChild.cloneNode(true);
    const key = "new" + counter++;
    row.querySelector("[name=v_default]").value = key;
    row.querySelector("[name=v_key]").value = key;
    body.append(row);
    refresh();
    row.querySelector("[name=v_flavor]").focus();
  });
  body.addEventListener("click", (e) => {
    const button = e.target.closest("[data-remove]");
    if (button) { button.closest("tr").remove(); refresh(); }
  });
  refresh();

  const photo = document.querySelector("#photo");
  const preview = document.querySelector("#preview");
  const note = document.querySelector("#photoNote");
  photo.addEventListener("change", () => {
    const file = photo.files[0];
    if (!file) return;
    // Перевірка тут лише для зручності, остаточно файл перевіряє сервер
    const problem = !/\.(png|jpe?g|webp)$/i.test(file.name) ? "Оберіть PNG, JPG, JPEG або WEBP"
      : file.size > 5 * 1024 * 1024 ? "Файл більший за 5 МБ, оберіть інший" : "";
    note.textContent = problem || file.name;
    note.classList.toggle("is-error", !!problem);
    if (problem) { photo.value = ""; return; }
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
  });
})();
