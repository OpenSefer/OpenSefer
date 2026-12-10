// Interface translation strings.
//
// The translation maps live in JSON so they can be edited in Weblate
// (which cannot parse .js). These JSON files are the source of truth, and
// every key is a stable ID (e.g. "header.log_in") — never English text:
//   i18n/interface/{en,he}.json - all interface strings, including ones scoped
//                                 to a specific component (namespace = the
//                                 component, e.g. "follow_button.follow")
// en.json is the Weblate source template and also supplies the English display
// text at runtime; he.json holds the Hebrew.
import interfaceEn from './i18n/interface/en.json';
import interfaceHe from './i18n/interface/he.json';

const Strings = {
  _i18nInterfaceStrings: {
    en: { ...interfaceEn },
    he: { ...interfaceHe },
  },
};

// OpenSefer divergence (PNSFR-9, Phase 5; marker
// otzar-strings-override-v3, formerly a webpack wrapper): the
// mobile About label drops "Sefaria" by re-pointing at upstream's
// own plain-About string; the two client page-title suffixes name
// OpenSefer; the otzar.display_mode* keys label the display-mode
// toggle (DropdownMenu.jsx, load-otzar-css.js).
const _otzarMaps = Strings._i18nInterfaceStrings;
if (_otzarMaps && _otzarMaps.en && _otzarMaps.he) {
  if (_otzarMaps.en['common.about']) {
    _otzarMaps.en['header.about_sefaria'] = _otzarMaps.en['common.about'];
  }
  if (_otzarMaps.he['common.about']) {
    _otzarMaps.he['header.about_sefaria'] = _otzarMaps.he['common.about'];
  }
  _otzarMaps.en['sefaria.sefaria_a_living_library_of_jewish_texts'] = 'OpenSefer';
  _otzarMaps.he['sefaria.sefaria_a_living_library_of_jewish_texts'] = 'OpenSefer';
  _otzarMaps.en['sefaria.texts_from_the_sefaria_library'] = 'Texts from OpenSefer';
  _otzarMaps.he['sefaria.texts_from_the_sefaria_library'] = 'מקורות מתוך ספריית OpenSefer';
  _otzarMaps.en['otzar.display_mode'] = 'Display Mode';
  _otzarMaps.he['otzar.display_mode'] = 'מצב תצוגה';
  _otzarMaps.en['otzar.display_mode_system'] = 'System';
  _otzarMaps.he['otzar.display_mode_system'] = 'מערכת';
  _otzarMaps.en['otzar.display_mode_light'] = 'Light';
  _otzarMaps.he['otzar.display_mode_light'] = 'בהיר';
  _otzarMaps.en['otzar.display_mode_dark'] = 'Dark';
  _otzarMaps.he['otzar.display_mode_dark'] = 'כהה';
}
Strings.otzarOverride = 'otzar-strings-override-v3';

export default Strings;
