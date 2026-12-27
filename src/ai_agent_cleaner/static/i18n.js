'use strict';

// The local server embeds the packaged catalogs. Only fixed UI copy is looked up.
// User names, paths, input values and code are never traversed after startup.
const t = (() => {
  const {languages, messages} = __CATALOG__;
  const root = document.documentElement;
  const picker = document.getElementById('language');
  const error = document.getElementById('languageError');
  const bindings = [];
  let column = -1;

  function translate(source, values) {
    const text = column < 0 || !Object.hasOwn(messages, source) ? source : messages[source][column];
    if (!values || typeof text !== 'string') return text;
    return text.replace(/\{(\w+)\}/g, (match, key) => Object.hasOwn(values, key) ? values[key] : match);
  }

  const nodes = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (nodes.nextNode()) {
    const node = nodes.currentNode;
    const source = node.data.trim();
    if (Object.hasOwn(messages, source)) {
      const original = node.data;
      bindings.push(() => {
        if (node.isConnected) node.data = original.replace(source, () => translate(source));
      });
    }
  }
  for (const node of document.querySelectorAll('[title],[aria-label],[placeholder]')) {
    for (const attribute of ['title', 'aria-label', 'placeholder']) {
      const source = node.getAttribute(attribute);
      if (source) bindings.push(() => node.setAttribute(attribute, translate(source)));
    }
  }

  function apply(choice, announce = true) {
    const preferred = (navigator.languages || [navigator.language]).map(value => value.toLowerCase().split('-')[0]);
    const system = preferred.find(lang => lang === 'en' || languages.includes(lang)) || 'en';
    const lang = choice === 'system' ? system : choice;
    column = languages.indexOf(lang);
    root.lang = ({zh: 'zh-Hans', pt: 'pt-BR'})[lang] || lang;
    root.dataset.language = choice;
    picker.value = choice;
    for (const update of bindings) update();
    const label = picker.querySelector('option[value="' + lang + '"]').textContent;
    document.getElementById('languageName').textContent = lang === 'pt' ? 'Português' : label;
    picker.title = translate('Interface language') + ' · ' + picker.selectedOptions[0].textContent;
    if (announce) document.dispatchEvent(new Event('languagechange'));
  }
  apply(root.dataset.language, false);
  picker.onchange = async () => {
    const language = picker.value;
    error.hidden = true;
    picker.disabled = true;
    apply(language);
    try {
      await requestJson('/api/language', {language});
    } catch {
      error.textContent = translate('Language changed for this session only.');
      error.hidden = false;
    } finally {
      picker.disabled = false;
    }
  };
  window.addEventListener('languagechange', () => {
    if (picker.value === 'system') apply('system');
  });
  return translate;
})();
