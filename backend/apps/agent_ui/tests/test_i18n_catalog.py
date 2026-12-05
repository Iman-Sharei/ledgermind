import string

from apps.agent_ui.services.i18n import MESSAGES, t

LANGS = ("fa", "en", "hy", "ru")


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_every_agent_message_exists_in_every_language_with_the_same_placeholders():
    for key, entry in MESSAGES.items():
        assert set(LANGS) <= set(entry), key
        for lang in LANGS:
            assert entry[lang].strip(), (key, lang)
            # A mismatch would make t() return the raw template ("{amount}") to the user.
            assert _fields(entry[lang]) == _fields(entry["en"]), (key, lang)


def test_armenian_and_russian_no_longer_fall_back_to_english():
    kwargs = {"name": "Groceries", "spent": "26000.00", "limit": "20000.00", "currency": "AMD"}
    assert t("insight_budget_over", "ru", **kwargs) == "Бюджет «Groceries» превышен: 26000.00 из 20000.00 AMD."
    assert t("insight_budget_over", "hy", **kwargs) == "«Groceries» բյուջեն գերազանցված է՝ 26000.00 / 20000.00 AMD։"
    assert t("type_expense", "hy") == "ծախս" and t("type_income", "ru") == "доход"
    assert t("insight_budget_over", "xx", **kwargs).startswith("“Groceries” budget exceeded")  # unknown → en
