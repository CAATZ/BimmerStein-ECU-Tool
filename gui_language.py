"""Translate presentation text while retaining the English source for live language changes."""
import json
import re
from functools import lru_cache
from pathlib import Path

from PyQt5.QtCore import QLibraryInfo, QLocale, QSettings, Qt, QTranslator
from PyQt5.QtWidgets import QApplication
from operator_text import OperatorText, substitute

LANGUAGES = {"en": "English", "es-MX": "Spanish", "fr-FR": "French"}
PREFERENCE = "appearance/language"
_language = "en"
_qt_translator = None


@lru_cache(maxsize=2)
def _catalog(language):
    path = Path(__file__).resolve().parent / "assets" / "i18n" / (language + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


def language():
    return _language


def numeric_locale():
    locale = QLocale.c() if _language == "en" else QLocale(_language)
    locale.setNumberOptions(QLocale.OmitGroupSeparator | QLocale.RejectGroupSeparator)
    return locale


def tr(source, *values):
    """Substitute only the declared numbered fields. Values may contain braces or paths."""
    if isinstance(source, OperatorText):
        return _render(_language, source.template, source.arguments)
    if isinstance(source, str) and not values and "\n" in source and _language != "en" and source.strip() not in _catalog(_language):
        return operator_message(source)
    return _render(_language, str(source), values)


@lru_cache(maxsize=2)
def _operator_templates(tag):
    """Index app-authored messages that a driver returned already formatted."""
    by_word = {}
    for template, translated in _catalog(tag).items():
        parts = re.split(r"\{(\d+)\}", template)
        if len(parts) not in (3, 5) or len(parts[0].strip()) < 5 or " " not in parts[0]:
            continue
        if len(parts) == 5 and not parts[2]:
            continue
        word = parts[0].partition(" ")[0]
        expression = "(.+?)".join(re.escape(text) for text in parts[::2])
        by_word.setdefault(word, []).append((
            sum(map(len, parts[::2])), re.compile(expression, re.DOTALL),
            tuple(map(int, parts[1::2])), translated))
    for rows in by_word.values():
        rows.sort(key=lambda row: -row[0])
    return by_word


def operator_message(source):
    """Translate operator prose, preserving filenames, codes and other inserted values."""
    if isinstance(source, OperatorText) or _language == "en":
        return tr(source)
    text = str(source)
    if text.strip() in _catalog(_language):
        return tr(text)
    if "\n" in text:
        return "\n".join(operator_message(line) for line in text.split("\n"))
    if len(text) <= 2048:
        for _, pattern, fields, translated in _operator_templates(_language).get(text.partition(" ")[0], ()):
            match = pattern.fullmatch(text)
            if match:
                values = dict(zip(fields, match.groups()))
                return re.sub(r"\{(\d+)\}", lambda m: values[int(m[1])], translated)
    return text


def _render(tag, source, values):
    translated = source
    if tag != "en":
        key = source.strip()
        catalog = _catalog(tag)
        replacement = catalog.get(key)
        if key.endswith(":") and key[:-1] in catalog:
            replacement = catalog[key[:-1]] + (" :" if tag == "fr-FR" else ":")
        if replacement is not None:
            translated = source.replace(key, replacement, 1)
    if not values:
        return translated
    if tag == "fr-FR" and ("bps" in source or "baud" in source):
        values = tuple(str(v).replace(",", "\u202f") if re.fullmatch(r"\d{1,3}(?:,\d{3})+", str(v)) else v
                       for v in values)
    return substitute(translated, tuple(
        _render(tag, value.template, value.arguments) if isinstance(value, OperatorText) else str(value)
        for value in values))


def bind(widget, prop, source, *values):
    """Remember only explicitly translatable properties, never text entered by the user."""
    if isinstance(source, OperatorText):
        source, values = source.template, source.arguments
    else:
        values = tuple(str(v) for v in values)
    if hasattr(widget, "setProperty"):
        widget.setProperty("_i18n_" + prop, (source, values))
    getattr(widget, "set" + prop[0].upper() + prop[1:])(tr(source, *values))
    return widget


def caption(widget, prop="text"):
    return bind(widget, prop, widget.property(prop))


def tab_title(tabs, index, source, *values):
    page = tabs.widget(index)
    page.setProperty("_i18n_tab", source)
    page.setProperty("_tab_arguments", tuple(map(str, values)))
    tabs.setTabText(index, tr(source, *values))


def tab(tabs, page, source, *values):
    index = tabs.addTab(page, tr(source, *values))
    tab_title(tabs, index, source, *values)
    return index


def headers(table, sources):
    table.setProperty("_i18n_headers", list(sources))
    table.setHorizontalHeaderLabels([tr(text) for text in sources])


def choice(combo, source, value):
    """The item data stays available to the engine in every language."""
    combo.addItem(tr(source), value)
    combo.setItemData(combo.count() - 1, source, Qt.UserRole + 32)
    combo.setProperty("_localized_choices", True)


def file_filters(specification):
    """Only the description of a Qt name filter is language dependent."""
    filters = []
    for item in specification.split(";;"):
        name, separator, patterns = item.partition(" (")
        filters.append(tr(name) + separator + patterns)
    return ";;".join(filters)


def menu_action(menu, source, *arguments):
    return bind(menu.addAction(source, *arguments), "text", source)


def apply_language(tag):
    global _language, _qt_translator
    tag = tag if tag in LANGUAGES else "en"
    if tag == _language:
        return
    if tag != "en":
        _catalog(tag)
    app = QApplication.instance()
    previous, _language = _language, tag
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if tag != "en":
        translator = QTranslator(app)
        bundled = Path(__file__).resolve().parent / "assets" / "i18n" / "qt"
        directory = str(bundled) if bundled.is_dir() else QLibraryInfo.location(QLibraryInfo.TranslationsPath)
        if translator.load("qtbase_" + tag[:2], directory):
            app.installTranslator(translator)
            _qt_translator = translator
    from PyQt5.QtWidgets import QMenu, QTabWidget
    from gui_controls import ConfigValueCombo
    widgets = app.allWidgets()
    actions = {action for menu in widgets if isinstance(menu, QMenu)
               for action in menu.actions() if action.property("_i18n_text")}
    for widget in [*widgets, *actions]:
        if widget.property("_localized_choices"):
            blocked = widget.blockSignals(True)
            try:
                for index in range(widget.count()):
                    source = widget.itemData(index, Qt.UserRole + 32)
                    if source is not None:
                        widget.setItemText(index, tr(source))
            finally:
                widget.blockSignals(blocked)
        if widget.property("_localized_number"):
            widget.setLocale(numeric_locale())
        if isinstance(widget, ConfigValueCombo):
            widget.refresh_language()
        for key in widget.dynamicPropertyNames():
            name = bytes(key).decode("utf-8", errors="replace")
            if not name.startswith("_i18n_") or name in ("_i18n_tab", "_i18n_headers"):
                continue
            source, values = widget.property(name)
            prop = name[6:]
            if widget.property(prop) == _render(previous, source, values):
                getattr(widget, "set" + prop[0].upper() + prop[1:])(tr(source, *values))
            else:
                # A file name, editable field or live reading has since replaced this label.
                widget.setProperty(name, None)
        if isinstance(widget, QTabWidget):
            for index in range(widget.count()):
                source = widget.widget(index).property("_i18n_tab")
                if source:
                    widget.setTabText(index, tr(source, *(widget.widget(index).property("_tab_arguments") or ())))
        sources = widget.property("_i18n_headers")
        if sources:
            widget.setHorizontalHeaderLabels([tr(text) for text in sources])


def load_preference(settings=None):
    if settings is None:
        settings = QSettings("BimmerStein", "ECU Tool")
    apply_language(settings.value(PREFERENCE, "en"))
