from openpyxl import Workbook

from src.importers.kz_hydro_registry import (
    extract_emails,
    extract_phones,
    is_scope_row,
    parse_coordinates,
    read_registry,
)


def test_scope():
    assert is_scope_row({
        "Форма": "ГЭС",
        "Регион": "АЛМАТИНСКАЯ ОБЛАСТЬ",
        "Район": "Енбекшиказахский",
    })

    assert is_scope_row({
        "Форма": "ГЭС",
        "Регион": "ЖАМБЫЛСКАЯ ОБЛАСТЬ",
        "Район": "Шуский",
    })

    assert is_scope_row({
        "Форма": "ГЭС",
        "Регион": "ЖАМБЫЛСКАЯ ОБЛАСТЬ",
        "Район": "Меркенский",
    })

    assert is_scope_row({
        "Форма": "ГЭС",
        "Регион": "ВОСТОЧНО-КАЗАХСТАНСКАЯ ОБЛАСТЬ",
        "Район": "Алтайский",
    })

    assert is_scope_row({
        "Форма": "ГЭС",
        "Регион": "АБАЙСКАЯ ОБЛАСТЬ",
    })

    assert not is_scope_row({
        "Форма": "ГЭС",
        "Регион": "",
    })

    assert not is_scope_row({
        "Форма": "ГЭС",
        "Регион": "Алматинская область",
        "Страна": "Кыргызстан",
    })

    assert not is_scope_row({
        "Форма": "СЭС",
        "Регион": "АЛМАТИНСКАЯ ОБЛАСТЬ",
    })


def test_contacts():
    assert "office@example.kz" in extract_emails(
        "office@example.kz, TEST@EXAMPLE.KZ"
    )

    phones = extract_phones(
        "8 727 2912965, 87015559530"
    )

    assert phones


def test_decimal_and_dms_coordinates():
    decimal = parse_coordinates(
        "Широта - 44.872152\n"
        "Долгота - 78.735989"
    )

    assert decimal["latitude"] == 44.872152
    assert decimal["longitude"] == 78.735989

    dms = parse_coordinates(
        'Широта - 43°16\'39.5"\n'
        'Долгота - 77°29\'42.33"'
    )

    assert 43.27 < dms["latitude"] < 43.29
    assert 77.49 < dms["longitude"] < 77.51


def test_swapped_dot_dms_is_repaired():
    result = parse_coordinates(
        "Широта - 80.59.222\n"
        "Долгота - 45.46.480"
    )

    assert 45 < result["latitude"] < 46
    assert 80 < result["longitude"] < 82


def test_forward_fill_continuation_rows(tmp_path):
    path = tmp_path / "registry.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "ВИЭ+"

    ws.append([
        "Наименование организации",
        "БИН",
        "Тип ГЭС",
        "Координаты",
        "Email",
        "Контакты",
        "Регион",
        "Район",
        "Форма",
        "Год ввода в эксплуатацию",
        "Суммарная установленная мощность (МВт)",
    ])

    ws.append([
        "ТОО «Каскад КГЭС»",
        "080840014210",
        "Плотинная",
        "Широта - 44.87\nДолгота - 78.73",
        "x@example.kz",
        "87054493542",
        "ОБЛАСТЬ ЖЕТЫСУ",
        "Ескельдинский",
        "ГЭС",
        1953,
        10.08,
    ])

    ws.append([
        None,
        None,
        None,
        "Широта - 44.88\nДолгота - 78.71",
        None,
        "Каратальская ГЭС-2, 87054493542",
        "ОБЛАСТЬ ЖЕТЫСУ",
        None,
        "ГЭС",
        2008,
        4.4,
    ])

    wb.save(path)

    rows = read_registry(path)

    assert len(rows) == 2
    assert (
        rows[1]["Наименование организации"]
        == "ТОО «Каскад КГЭС»"
    )
    assert rows[1]["БИН"] == "080840014210"
    assert rows[1]["Район"] == "Ескельдинский"
