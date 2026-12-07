(function () {
  var preference = document.getElementById('theme-preference');
  var storageKey = 'theme-preference';

  if (!preference) {
    return;
  }

  try {
    var savedPreference = localStorage.getItem(storageKey);
    preference.value = savedPreference === 'light' || savedPreference === 'dark' ? savedPreference : 'system';
  } catch (error) {
    preference.value = 'system';
  }

  preference.addEventListener('change', function () {
    var selectedPreference = preference.value;

    if (selectedPreference === 'system') {
      delete document.documentElement.dataset.theme;
    } else {
      document.documentElement.dataset.theme = selectedPreference;
    }

    try {
      if (selectedPreference === 'system') {
        localStorage.removeItem(storageKey);
      } else {
        localStorage.setItem(storageKey, selectedPreference);
      }
    } catch (error) {}
  });
}());
