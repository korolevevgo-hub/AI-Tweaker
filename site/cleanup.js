'use strict';

// This local example only adds the illustrative sizes printed next to the boxes.
const sample = document.getElementById('selection');
const choices = [...sample.querySelectorAll('input')];
const reset = document.getElementById('reset');
const total = sample.querySelector('output');

function updateTotal() {
  const selected = choices.filter(box => box.checked);
  const size = selected.reduce((sum, box) => sum + Number(box.value), 0);
  total.querySelector('span').textContent = 'Выбрано ' + selected.length + ' из ' + choices.length;
  total.querySelector('strong').textContent = size + ' МиБ';
  reset.disabled = choices.every(box => box.checked === box.defaultChecked);
}

sample.querySelector('fieldset').disabled = false;
reset.hidden = false;
sample.addEventListener('change', updateTotal);
reset.addEventListener('click', () => {
  for (const box of choices) box.checked = box.defaultChecked;
  updateTotal();
  choices[0].focus();
});
window.addEventListener('pageshow', updateTotal);
updateTotal();
