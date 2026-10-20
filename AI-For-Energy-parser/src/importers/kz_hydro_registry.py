from __future__ import annotations

import argparse
import json
import re
import uuid
from pathlib import Path

from openpyxl import load_workbook

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.semantics.ids import relation_id
from src.semantics.store import SemanticStore
from src.scope.hydro_scope import is_kazakhstan_hydropower_row


SOURCE_NAME = "kz-renewable-registry-hydro"
SHEET_NAME = "ВИЭ+"

KAZAKHSTAN_REGIONS = frozenset({
    "Abay Region",
    "Akmola Region",
    "Aktobe Region",
    "Almaty Region",
    "Atyrau Region",
    "East Kazakhstan Region",
    "Jambyl Region",
    "Jetisu Region",
    "Karaganda Region",
    "Kostanay Region",
    "Kyzylorda Region",
    "Mangystau Region",
    "North Kazakhstan Region",
    "Pavlodar Region",
    "Turkistan Region",
    "Ulytau Region",
    "West Kazakhstan Region",
    "Almaty City",
    "Astana City",
    "Shymkent City",
})

REGION_ALIASES = {
    "абайская область": "Abay Region",
    "абай облысы": "Abay Region",
    "акмолинская область": "Akmola Region",
    "ақмола облысы": "Akmola Region",
    "актюбинская область": "Aktobe Region",
    "ақтөбе облысы": "Aktobe Region",
    "алматинская область": "Almaty Region",
    "алматы облысы": "Almaty Region",
    "атырауская область": "Atyrau Region",
    "атырау облысы": "Atyrau Region",
    "восточно-казахстанская область": "East Kazakhstan Region",
    "шығыс қазақстан облысы": "East Kazakhstan Region",
    "область жетысу": "Jetisu Region",
    "область жетісу": "Jetisu Region",
    "жетысуская область": "Jetisu Region",
    "жетісу облысы": "Jetisu Region",
    "жамбылская область": "Jambyl Region",
    "жамбыл облысы": "Jambyl Region",
    "карагандыская область": "Karaganda Region",
    "карагандинская область": "Karaganda Region",
    "қарағанды облысы": "Karaganda Region",
    "костанайская область": "Kostanay Region",
    "қостанай облысы": "Kostanay Region",
    "кызылординская область": "Kyzylorda Region",
    "қызылорда облысы": "Kyzylorda Region",
    "мангистауская область": "Mangystau Region",
    "мангыстауская область": "Mangystau Region",
    "маңғыстау облысы": "Mangystau Region",
    "северо-казахстанская область": "North Kazakhstan Region",
    "солтүстік қазақстан облысы": "North Kazakhstan Region",
    "павлодарская область": "Pavlodar Region",
    "павлодар облысы": "Pavlodar Region",
    "туркестанская область": "Turkistan Region",
    "түркістан облысы": "Turkistan Region",
    "область улытау": "Ulytau Region",
    "ұлытау облысы": "Ulytau Region",
    "западно-казахстанская область": "West Kazakhstan Region",
    "батыс қазақстан облысы": "West Kazakhstan Region",
    "г. алматы": "Almaty City",
    "город алматы": "Almaty City",
    "г. астана": "Astana City",
    "город астана": "Astana City",
    "г. шымкент": "Shymkent City",
    "город шымкент": "Shymkent City",
}

DISTRICT_ALIASES = {
    "шуский": "Shu District",
    "шуский район": "Shu District",
    "шу ауданы": "Shu District",
    "кордайский": "Korday District",
    "кордайский район": "Korday District",
    "қордай ауданы": "Korday District",
    "мойынкумский": "Moiynkum District",
    "моинкумский": "Moiynkum District",
    "мойынкумский район": "Moiynkum District",
    "моинкумский район": "Moiynkum District",
    "мойынқұм ауданы": "Moiynkum District",
}

ASSERTION_NAMESPACE = uuid.UUID(
    "b02785cc-5b43-4b71-a559-c0082d7a6671"
)

GENERATION_COLUMN_RE = re.compile(
    r"Выработка\s+за\s+([1-4])\s+квартал\s+(20\d{2})\s+года?",
    flags=re.I,
)


def clean(value) -> str:
    return " ".join(
        str(value or "")
        .replace("\xa0", " ")
        .strip()
        .split()
    )


def normalize_bin(value) -> str | None:
    text = re.sub(
        r"\D",
        "",
        clean(value),
    )

    if not text:
        return None

    return (
        text.zfill(12)
        if len(text) < 12
        else text
    )


def normalize_region(value) -> str | None:
    text = clean(value)

    if not text:
        return None

    return REGION_ALIASES.get(
        text.casefold(),
        text.title(),
    )


def normalize_district(value) -> str | None:
    text = clean(value)

    if not text:
        return None

    return DISTRICT_ALIASES.get(
        text.casefold(),
        text,
    )


def normalize_display_quotes(value: str) -> tuple[str, list[str]]:
    """
    Conservative display-only cleanup.

    Raw source text remains in source_refs/raw_row.
    We only repair an obviously unmatched Russian opening quote.
    """
    text = clean(value)
    notes = []

    if "«" in text and "»" not in text and '"' in text:
        # Example source typo: ТОО «Коринская ГЭС"
        text = text.replace('"', "»", 1)
        notes.append("normalized_unmatched_russian_quote")

    return text, notes


def is_scope_row(row: dict) -> bool:
    country = next(
        (
            clean(row.get(key))
            for key in ("Страна", "Country", "Country/area")
            if clean(row.get(key))
        ),
        "Kazakhstan",
    )
    if not is_kazakhstan_hydropower_row({
        "Country/area": country,
        "Type": "hydropower" if clean(row.get("Форма")).casefold() == "гэс" else clean(row.get("Форма")),
    }):
        return False

    region = normalize_region(
        row.get("Регион")
    )

    return region in KAZAKHSTAN_REGIONS


def extract_emails(value) -> list[str]:
    text = clean(value)

    if not text:
        return []

    matches = re.findall(
        r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}",
        text,
        flags=re.I,
    )

    return sorted({
        match.strip(" .,;").lower()
        for match in matches
    })


def _normalize_kz_phone_digits(digits: str) -> str | None:
    """
    Return one normalized Kazakhstan-like phone number only when
    the digit count is unambiguous.

    We deliberately prefer losing an ambiguous phone over fabricating
    a giant concatenated number.
    """
    digits = re.sub(
        r"\D",
        "",
        digits,
    )

    if len(digits) == 11:
        if digits.startswith("8"):
            return "+7" + digits[1:]
        if digits.startswith("7"):
            return "+" + digits

    if (
        len(digits) == 10
        and digits.startswith("7")
    ):
        return "+7" + digits

    return None


def extract_phones_with_warnings(
    value,
) -> tuple[list[str], list[str]]:
    raw = str(value or "")

    if not raw.strip():
        return [], []

    text = (
        raw.replace("\xa0", " ")
        .replace("\r", "\n")
    )

    # Remove emails before phone parsing.
    text = re.sub(
        r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}",
        " ",
        text,
        flags=re.I,
    )

    phones = []

    # Exact Kazakhstan 11-digit forms with optional visual separators.
    pattern_11 = re.compile(
        r"(?<!\d)"
        r"(?:\+?\s*7|8)"
        r"[\s().\-]*\d{3}"
        r"[\s().\-]*\d{3}"
        r"[\s().\-]*\d{2}"
        r"[\s().\-]*\d{2}"
        r"(?!\d)"
    )

    for match in pattern_11.finditer(text):
        phone = _normalize_kz_phone_digits(
            match.group(0)
        )
        if phone and phone not in phones:
            phones.append(phone)

    # Some workbooks omit the trunk/country prefix and leave a 10-digit
    # Kazakhstan number beginning with 7.
    pattern_10 = re.compile(
        r"(?<!\d)"
        r"7"
        r"[\s().\-]*\d{3}"
        r"[\s().\-]*\d{3}"
        r"[\s().\-]*\d{2}"
        r"[\s().\-]*\d"
        r"(?!\d)"
    )

    for match in pattern_10.finditer(text):
        phone = _normalize_kz_phone_digits(
            match.group(0)
        )
        if phone and phone not in phones:
            phones.append(phone)

    warnings = []

    # Any long digit run that was not safely segmented is preserved
    # in raw_contact_text and explicitly reported.
    for run in re.findall(
        r"\d{12,}",
        re.sub(r"[\s().\-]", "", text),
    ):
        warnings.append(
            "ambiguous_concatenated_digits:"
            + run[:80]
        )

    return phones, sorted(set(warnings))


def extract_phones(value) -> list[str]:
    return extract_phones_with_warnings(
        value
    )[0]


def _dms_to_decimal(
    degrees: float,
    minutes: float,
    seconds: float,
) -> float:
    return (
        degrees
        + minutes / 60.0
        + seconds / 3600.0
    )


def _parse_one_coordinate(
    value: str,
) -> float | None:
    text = clean(value)

    if not text:
        return None

    text = (
        text.replace(",", ".")
        .replace("З", "3")
        .replace("з", "3")
        .replace("|", "'")
        .replace("’", "'")
        .replace("′", "'")
        .replace("″", '"')
    )

    # In the workbook the hyphen after "Широта"/"Долгота" is a separator,
    # not a negative sign.
    text = re.sub(
        r"^\s*(?:широта|долгота)\s*[-:–—]?\s*",
        "",
        text,
        flags=re.I,
    )

    match = re.search(
        r"(-?\d{1,3}(?:\.\d+)?)\s*°\s*"
        r"(\d{1,2}(?:\.\d+)?)\s*[' ]\s*"
        r"(\d{1,2}(?:\.\d+)?)",
        text,
    )
    if match:
        deg, minute, second = map(
            float,
            match.groups(),
        )
        sign = (
            -1.0
            if deg < 0
            else 1.0
        )
        return sign * _dms_to_decimal(
            abs(deg),
            minute,
            second,
        )

    match = re.search(
        r"(-?\d{1,3})\.(\d{1,2})\.(\d{2,3})",
        text,
    )
    if match:
        deg = float(match.group(1))
        minute = float(match.group(2))
        sec_token = match.group(3)
        second = float(sec_token)

        if len(sec_token) == 3:
            second = second / 10.0

        sign = (
            -1.0
            if deg < 0
            else 1.0
        )

        return sign * _dms_to_decimal(
            abs(deg),
            minute,
            second,
        )

    match = re.search(
        r"-?\d{1,3}(?:\.\d+)?",
        text,
    )

    if not match:
        return None

    try:
        return float(
            match.group(0)
        )
    except ValueError:
        return None


def parse_coordinates(value) -> dict:
    raw = str(value or "")

    if not raw.strip():
        return {
            "latitude": None,
            "longitude": None,
            "coordinate_variants": [],
            "coordinate_quality": "missing",
            "raw_coordinates": "",
        }

    normalized = (
        raw.replace("\r", "\n")
        .replace(
            "Долгота",
            "\nДолгота",
        )
        .replace(
            "долгота",
            "\nдолгота",
        )
    )

    lat_chunks = []
    lon_chunks = []

    for line in normalized.splitlines():
        low = line.casefold()

        if "широт" in low:
            lat_chunks.append(line)

        if "долгот" in low:
            lon_chunks.append(line)

    pairs = []

    for lat_text, lon_text in zip(
        lat_chunks,
        lon_chunks,
    ):
        lat = _parse_one_coordinate(
            lat_text
        )
        lon = _parse_one_coordinate(
            lon_text
        )

        if lat is None or lon is None:
            continue

        # Detect obvious swapped coordinates in Kazakhstan.
        if (
            not 39.0 <= lat <= 56.5
            and 39.0 <= lon <= 56.5
            and 45.0 <= lat <= 88.5
        ):
            lat, lon = lon, lat

        if (
            39.0 <= lat <= 56.5
            and 45.0 <= lon <= 88.5
        ):
            pair = (
                round(lat, 8),
                round(lon, 8),
            )

            if pair not in pairs:
                pairs.append(pair)

    if not pairs:
        return {
            "latitude": None,
            "longitude": None,
            "coordinate_variants": [],
            "coordinate_quality": "unparsed",
            "raw_coordinates": clean(raw),
        }

    if len(pairs) == 1:
        lat, lon = pairs[0]

        return {
            "latitude": lat,
            "longitude": lon,
            "coordinate_variants": [{
                "latitude": lat,
                "longitude": lon,
            }],
            "coordinate_quality": "source_parsed",
            "raw_coordinates": clean(raw),
        }

    return {
        "latitude": None,
        "longitude": None,
        "coordinate_variants": [
            {
                "latitude": lat,
                "longitude": lon,
            }
            for lat, lon in pairs
        ],
        "coordinate_quality": "multi_point_source",
        "raw_coordinates": clean(raw),
    }


def administrative_address(
    region: str | None,
    district: str | None,
) -> str | None:
    parts = [
        clean(region),
        clean(district),
    ]

    parts = [
        part
        for part in parts
        if part
    ]

    return ", ".join(parts) or None


def normalize_organization_name(
    value: str,
) -> tuple[str, list[str]]:
    """
    Canonical organization display policy.

    canonical_name contains only the legal organization name.
    Capacities, HPP lists, former names, explanatory text and registry
    row details stay in aliases/source_refs/metadata, never in the title.
    """
    raw, quote_notes = normalize_display_quotes(
        value
    )
    text = clean(raw)
    notes = list(quote_notes)

    if not text:
        return "", notes

    # Historical-name annotations can appear before the source's closing
    # outer quote, e.g.:
    # ТОО «EC Energy Qazaqstan (ранее ТОО «Завод электрокабель»)
    history = re.search(
        r"\s*\((?:ранее|бывш\.?|бвыш\.?)\b",
        text,
        flags=re.I,
    )
    history_cut = (
        history.start()
        if history
        else None
    )

    legal = re.match(
        r"^\s*(ТОО|АО|ИП|ГКП|КГП|РГП|ТОО/СП|LLP|JSC)\s+«",
        text,
        flags=re.I,
    )

    if legal:
        prefix = legal.group(1)
        body_start = legal.end()

        closing = text.find(
            "»",
            body_start,
        )

        # If a "former name" annotation starts before the first visible
        # closing quote, the first closing quote belongs to the nested
        # former organization, not to the outer organization.
        if (
            history_cut is not None
            and (
                closing == -1
                or history_cut < closing
            )
        ):
            body = text[
                body_start:
                history_cut
            ].strip(
                " «»()-,"
            )
            notes.append(
                "former_name_removed_from_canonical"
            )
        elif closing != -1:
            body = text[
                body_start:
                closing
            ].strip()
        else:
            body = text[
                body_start:
            ].strip(
                " «»()-,"
            )

        if body:
            canonical = (
                f"{prefix.upper()} "
                f"«{body}»"
            )

            tail = text[
                (
                    closing + 1
                    if closing != -1
                    and not (
                        history_cut is not None
                        and history_cut < closing
                    )
                    else (
                        history_cut
                        if history_cut is not None
                        else len(text)
                    )
                ):
            ].strip()

            if tail:
                notes.append(
                    "source_suffix_removed_from_canonical"
                )

            if re.search(
                r"\bмвт\b",
                text,
                flags=re.I,
            ):
                notes.append(
                    "capacity_annotation_removed_from_canonical"
                )

            if text.casefold().count(
                "гэс"
            ) > canonical.casefold().count(
                "гэс"
            ):
                notes.append(
                    "hpp_annotation_removed_from_canonical"
                )

            return (
                canonical,
                sorted(set(notes)),
            )

    # Fallback for unquoted names: remove only clearly non-name suffixes.
    canonical = text

    canonical = re.sub(
        r"\s*\((?:ранее|бывш\.?|бвыш\.?).*$",
        "",
        canonical,
        flags=re.I,
    ).strip()

    canonical = re.sub(
        r"\s*-\s*\([^)]*\bГЭС\b.*$",
        "",
        canonical,
        flags=re.I,
    ).strip()

    canonical = re.sub(
        r"\s*\([^)]*\bМВт\b[^)]*\)\s*$",
        "",
        canonical,
        flags=re.I,
    ).strip()

    if canonical != text:
        notes.append(
            "source_annotation_removed_from_canonical"
        )

    return (
        canonical,
        sorted(set(notes)),
    )


def _organization_inner_name(
    canonical_organization: str,
) -> str:
    match = re.match(
        r"^(?:ТОО|АО|ИП|ГКП|КГП|РГП|LLP|JSC)\s+«(.+)»$",
        clean(canonical_organization),
        flags=re.I,
    )

    if match:
        return clean(
            match.group(1)
        )

    return clean(
        canonical_organization
    )


def _explicit_hpp_mentions(
    value: str,
) -> list[str]:
    """
    Extract source-visible HPP names for metadata/disambiguation.

    This is intentionally conservative. The result is never used to guess
    which one of several HPPs belongs to a particular source row.
    """
    text = clean(value)

    if not text:
        return []

    mentions = []

    # Parenthetical names such as:
    # (Верхне-Басканская ГЭС)
    # (Койлыкская ГЭС-3 (Антоновская), Бибаканская ГЭС-4 ...)
    for match in re.finditer(
        r"([А-ЯA-ZӘІҢҒҮҰҚӨҺЁ][^,;()]{0,90}\bГЭС(?:-\d+)?)",
        text,
        flags=re.I,
    ):
        candidate = clean(
            match.group(1)
        ).strip(
            " -–—()«»"
        )

        # Remove legal-organization prefix if regex started too early.
        candidate = re.sub(
            r"^(?:ТОО|АО|LLP|JSC)\s+«[^»]+»\s*",
            "",
            candidate,
            flags=re.I,
        ).strip()

        if (
            candidate
            and candidate
            not in mentions
        ):
            mentions.append(
                candidate
            )

    return mentions


def _station_name_from_legal_org(
    organization_name: str,
) -> str | None:
    """
    Derive a plant display name only when the legal organization's own
    quoted name is itself clearly one plant name.

    Cascade/plural organization names are not treated as a single plant.
    """
    inner = _organization_inner_name(
        organization_name
    )
    folded = inner.casefold()

    if (
        "гэс" not in folded
        and "кгэс" not in folded
    ):
        return None

    if (
        "каскад" in folded
        or "гэс" in folded
        and (
            "гэс," in folded
            or "гэс)" in folded
        )
    ):
        return None

    # KGES commonly denotes "cascade of HPPs", not a single proper HPP name.
    if (
        "кгэс" in folded
        and "гэс-" not in folded
    ):
        return None

    return inner


def explicit_station_name(
    organization: str,
    contacts: str,
    source_row: int,
) -> tuple[str, str]:
    """
    Stable canonical HPP naming contract.

    Public quality flags remain backward-compatible with V14.5P.2/P.3:
      - explicit_organization_label
      - explicit_organization_label_quote_normalized
      - explicit_contact_label
      - explicit_contact_label_quote_normalized
      - multi_hpp_organization_needs_disambiguation
      - registry_hpp_without_explicit_name

    Naming policy:
      1) explicit contact HPP label;
      2) legal organization's own name if it clearly denotes one HPP;
      3) one explicit HPP annotation outside the legal name;
      4) explicit suffix such as "ГЭС-2";
      5) short transparent proxy label.

    Measurements, capacities, former names and lists of several HPPs never
    enter canonical_name.
    """
    contact_prefix = re.split(
        r"[,;]",
        clean(contacts),
        maxsplit=1,
    )[0].strip()

    if (
        "гэс" in contact_prefix.casefold()
        and len(contact_prefix) <= 120
    ):
        display, notes = normalize_display_quotes(
            contact_prefix
        )

        display = re.sub(
            r"^(?:ТОО|АО|LLP|JSC)\s+«?(.+?)»?$",
            r"\1",
            display,
            flags=re.I,
        ).strip(" «»")

        return (
            display,
            (
                "explicit_contact_label"
                if not notes
                else "explicit_contact_label_quote_normalized"
            ),
        )

    org_raw = clean(
        organization
    )

    canonical_org, org_notes = (
        normalize_organization_name(
            org_raw
        )
    )

    # First inspect the cleaned legal name itself.
    # This is what makes ТОО «ГЭС Лепсы» -> ГЭС Лепсы.
    legal_hpp = _station_name_from_legal_org(
        canonical_org
    )

    if legal_hpp:
        return (
            legal_hpp,
            (
                "explicit_organization_label"
                if not org_notes
                else "explicit_organization_label_quote_normalized"
            ),
        )

    mentions = _explicit_hpp_mentions(
        org_raw
    )

    organization_inner = (
        _organization_inner_name(
            canonical_org
        )
    )

    annotation_mentions = []

    for item in mentions:
        item = clean(item)

        if not item:
            continue

        if re.match(
            r"^(?:ТОО|АО|LLP|JSC)\b",
            item,
            flags=re.I,
        ):
            continue

        if (
            _norm_name_for_compare(item)
            == _norm_name_for_compare(
                organization_inner
            )
        ):
            continue

        if item not in annotation_mentions:
            annotation_mentions.append(
                item
            )

    if len(annotation_mentions) == 1:
        return (
            annotation_mentions[0],
            "explicit_hpp_annotation",
        )

    suffix_match = re.search(
        r"»\s*(ГЭС-\d+)\b",
        org_raw,
        flags=re.I,
    )

    if suffix_match:
        company = _organization_inner_name(
            canonical_org
        )

        return (
            f"{company} {suffix_match.group(1)}",
            "explicit_organization_label",
        )

    if len(annotation_mentions) > 1:
        return (
            f"ГЭС при {canonical_org} "
            f"[строка реестра {source_row}]",
            "multi_hpp_organization_needs_disambiguation",
        )

    return (
        f"ГЭС при {canonical_org} "
        f"[строка реестра {source_row}]",
        "registry_hpp_without_explicit_name",
    )

def _norm_name_for_compare(
    value: str,
) -> str:
    return re.sub(
        r"[^0-9a-zа-яәіңғүұқөһ]+",
        "",
        clean(value).casefold(),
        flags=re.I,
    )

def read_registry(
    path: str | Path,
) -> list[dict]:
    workbook = load_workbook(
        filename=path,
        read_only=True,
        data_only=True,
    )

    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(
                f'Workbook is missing sheet "{SHEET_NAME}".'
            )

        sheet = workbook[
            SHEET_NAME
        ]

        iterator = sheet.iter_rows(
            values_only=True
        )

        headers = [
            clean(value)
            for value
            in next(iterator)
        ]

        required = {
            "Наименование организации",
            "БИН",
            "Координаты",
            "Email",
            "Контакты",
            "Регион",
            "Район",
            "Форма",
            "Суммарная установленная мощность (МВт)",
        }

        missing = sorted(
            required - set(headers)
        )

        if missing:
            raise ValueError(
                "Missing expected columns: "
                + ", ".join(missing)
            )

        state = {
            "organization": "",
            "bin": "",
            "email": "",
            "region": "",
            "district": "",
            "hydropower_type": "",
        }

        output = []

        for source_row, values in enumerate(
            iterator,
            start=2,
        ):
            row = {
                header: (
                    values[index]
                    if index < len(values)
                    else None
                )
                for index, header
                in enumerate(headers)
                if header
            }

            if row.get(
                "Наименование организации"
            ):
                state["organization"] = clean(
                    row.get(
                        "Наименование организации"
                    )
                )

            if row.get("БИН"):
                state["bin"] = (
                    normalize_bin(
                        row.get("БИН")
                    )
                    or ""
                )

            if row.get("Email"):
                state["email"] = clean(
                    row.get("Email")
                )

            if row.get("Регион"):
                state["region"] = clean(
                    row.get("Регион")
                )

            if row.get("Район"):
                state["district"] = clean(
                    row.get("Район")
                )

            if row.get("Тип ГЭС"):
                state["hydropower_type"] = clean(
                    row.get("Тип ГЭС")
                )

            normalized = {
                **row,
                "Наименование организации":
                    clean(
                        row.get(
                            "Наименование организации"
                        )
                    )
                    or state["organization"],
                "БИН":
                    normalize_bin(
                        row.get("БИН")
                    )
                    or state["bin"],
                "Email":
                    clean(
                        row.get("Email")
                    )
                    or state["email"],
                "Регион":
                    clean(
                        row.get("Регион")
                    )
                    or state["region"],
                "Район":
                    clean(
                        row.get("Район")
                    )
                    or state["district"],
                "Тип ГЭС":
                    clean(
                        row.get("Тип ГЭС")
                    )
                    or state[
                        "hydropower_type"
                    ],
                "_source_row":
                    source_row,
            }

            if not is_scope_row(
                normalized
            ):
                continue

            output.append(
                normalized
            )

        return output

    finally:
        workbook.close()


def _float(value) -> float | None:
    if value in (
        None,
        "",
    ):
        return None

    try:
        return float(
            str(value).replace(
                ",",
                ".",
            )
        )
    except (
        TypeError,
        ValueError,
    ):
        return None


def _int(value) -> int | None:
    numeric = _float(value)

    if numeric is None:
        return None

    return int(numeric)


# V14_5R_REGISTRY_METRICS
WORKFORCE_FEMALE_COLUMN = "Женские рабочие места"
WORKFORCE_MALE_COLUMN = "Мужские рабочие места"
TARIFF_COLUMN = "Тариф"


def _registry_metric_raw(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.casefold() in {"nan", "none", "null"}:
        return None
    return text


def _registry_job_count(value, *, field_name: str):
    raw = _registry_metric_raw(value)
    if raw is None:
        return None, None, []
    numeric = _float(value)
    if numeric is None:
        return None, raw, [f"WORKFORCE_NON_NUMERIC:{field_name}"]
    if numeric < 0:
        return None, raw, [f"WORKFORCE_NEGATIVE:{field_name}"]
    if not float(numeric).is_integer():
        return None, raw, [f"WORKFORCE_NON_INTEGER:{field_name}"]
    return int(numeric), raw, []


def extract_workforce_metrics(raw_row: dict, *, station_name_quality: str | None = None) -> dict:
    female, female_raw, female_flags = _registry_job_count(
        raw_row.get(WORKFORCE_FEMALE_COLUMN), field_name="female_jobs"
    )
    male, male_raw, male_flags = _registry_job_count(
        raw_row.get(WORKFORCE_MALE_COLUMN), field_name="male_jobs"
    )
    flags = list(female_flags + male_flags)
    source_has_workforce = female_raw is not None or male_raw is not None
    total = None
    derivation = None
    if female is not None and male is not None:
        total = female + male
        derivation = "DERIVED_SUM_OF_GENDER_COUNTS"
    if source_has_workforce and station_name_quality == "multi_hpp_organization_needs_disambiguation":
        flags.append("SOURCE_ROW_SCOPE_UNCLEAR_MULTIPLE_HPP_ORGANIZATION")
    return {
        "female_jobs": female,
        "male_jobs": male,
        "total_jobs": total,
        "female_jobs_raw": female_raw,
        "male_jobs_raw": male_raw,
        "total_jobs_derivation": derivation,
        "source_has_workforce": source_has_workforce,
        "quality_flags": sorted(set(flags)),
    }


def extract_tariff_metric(raw_row: dict) -> dict:
    value = raw_row.get(TARIFF_COLUMN)
    raw = _registry_metric_raw(value)
    numeric = _float(value) if raw is not None else None
    flags = []
    if raw is not None and numeric is None:
        flags.append("TARIFF_NON_NUMERIC")
    if numeric is not None and numeric < 0:
        flags.append("TARIFF_NEGATIVE")
        numeric = None
    return {
        "tariff_value": numeric,
        "tariff_value_raw": raw,
        "tariff_unit": None,
        "unit_status": "UNSPECIFIED_IN_SOURCE",
        "source_column": TARIFF_COLUMN,
        "quality_flags": flags,
    }

def extract_generation_cells(
    raw_row: dict,
) -> list[dict]:
    """
    Preserve the source column and raw cell representation.

    The workbook does not state a generation unit in these column headers,
    so generation_unit intentionally remains NULL/unknown downstream.
    """
    output = []

    for key, value in raw_row.items():
        header = clean(key)
        match = GENERATION_COLUMN_RE.search(
            header
        )

        if not match:
            continue

        quarter = int(
            match.group(1)
        )
        year = int(
            match.group(2)
        )

        numeric = _float(value)

        output.append({
            "year": year,
            "quarter": quarter,
            "generation_value": numeric,
            "generation_value_raw": (
                None
                if value is None
                else str(value)
            ),
            "source_column": header,
            "generation_unit": None,
            "unit_status": "UNSPECIFIED_IN_SOURCE",
            "source_cell_type": (
                type(value).__name__
                if value is not None
                else "NoneType"
            ),
        })

    return output


def _assertion_id(
    relation_id_value: str,
    source_row: int,
) -> str:
    payload = (
        f"{SOURCE_NAME}|"
        f"{relation_id_value}|"
        f"{source_row}"
    )

    return (
        "assert_"
        + uuid.uuid5(
            ASSERTION_NAMESPACE,
            payload,
        ).hex
    )


def _upsert_relation(
    relations: dict[
        str,
        CanonicalRelation,
    ],
    assertions: dict[
        str,
        CanonicalAssertion,
    ],
    *,
    subject_entity_id: str,
    predicate: str,
    object_entity_id: str,
    source_row: int,
    source_text: str,
) -> None:
    rid = relation_id(
        subject_entity_id=
            subject_entity_id,
        predicate=predicate,
        object_entity_id=
            object_entity_id,
    )

    if rid not in relations:
        relations[rid] = (
            CanonicalRelation(
                relation_id=rid,
                subject_entity_id=
                    subject_entity_id,
                predicate=predicate,
                object_entity_id=
                    object_entity_id,
                status="ACTIVE",
                metadata={
                    "source_name":
                        SOURCE_NAME,
                    "source_sheet":
                        SHEET_NAME,
                    "source_row":
                        source_row,
                },
            )
        )

    aid = _assertion_id(
        rid,
        source_row,
    )

    assertions[aid] = (
        CanonicalAssertion(
            assertion_id=aid,
            relation_id=rid,
            asset_id=(
                f"local:{SOURCE_NAME}:"
                f"{source_row}"
            ),
            source_name=SOURCE_NAME,
            evidence_ids=[],
            confidence=1.0,
            extraction_method=(
                "deterministic_kz_hydro_registry_v14_5p3"
            ),
            source_text=
                source_text[:4000],
            metadata={
                "source_sheet":
                    SHEET_NAME,
                "source_row":
                    source_row,
            },
        )
    )


def _source_ref_is_ours(ref) -> bool:
    return (
        getattr(
            ref,
            "source_name",
            None,
        )
        == SOURCE_NAME
        or str(
            getattr(
                ref,
                "asset_id",
                "",
            )
        ).startswith(
            f"local:{SOURCE_NAME}"
        )
    )


def purge_source_canonical() -> dict:
    """
    Remove only the canonical/semantic projection contributed by this
    registry adapter. This repairs the already-imported V14.5P/P.2
    entities whose canonical names contained internal identity strings.
    """
    registry = EntityRegistry()
    store = SemanticStore()

    removed_entity_ids = set()
    detached_source_refs = 0

    for entity_id, entity in list(
        registry.entities.items()
    ):
        refs = list(
            getattr(
                entity,
                "source_refs",
                [],
            )
        )

        ours = [
            ref
            for ref in refs
            if _source_ref_is_ours(ref)
        ]

        if not ours:
            continue

        others = [
            ref
            for ref in refs
            if not _source_ref_is_ours(ref)
        ]

        if not others:
            removed_entity_ids.add(
                entity_id
            )
            del registry.entities[
                entity_id
            ]
            continue

        detached_source_refs += len(
            ours
        )
        entity.source_refs = others

        metadata = dict(
            getattr(
                entity,
                "metadata",
                {},
            )
        )

        if (
            metadata.get(
                "source_name"
            )
            == SOURCE_NAME
        ):
            metadata.pop(
                "source_name",
                None,
            )

        entity.metadata = metadata

    # Rebuild lookup if the method exists in this repository version.
    rebuild = getattr(
        registry,
        "_rebuild_lookup",
        None,
    )
    if callable(rebuild):
        rebuild()

    registry.save()

    all_assertions = (
        store.load_assertions()
    )
    all_relations = (
        store.load_relations()
    )

    kept_assertions = [
        assertion
        for assertion
        in all_assertions
        if (
            getattr(
                assertion,
                "source_name",
                None,
            )
            != SOURCE_NAME
            and not str(
                getattr(
                    assertion,
                    "asset_id",
                    "",
                )
            ).startswith(
                f"local:{SOURCE_NAME}"
            )
        )
    ]

    remaining_assertion_relation_ids = {
        assertion.relation_id
        for assertion
        in kept_assertions
    }

    kept_relations = []

    for relation in all_relations:
        if (
            relation.subject_entity_id
            in removed_entity_ids
            or relation.object_entity_id
            in removed_entity_ids
        ):
            continue

        relation_source = (
            getattr(
                relation,
                "metadata",
                {},
            )
            or {}
        ).get(
            "source_name"
        )

        if (
            relation_source
            == SOURCE_NAME
            and relation.relation_id
            not in remaining_assertion_relation_ids
        ):
            continue

        kept_relations.append(
            relation
        )

    store.save(
        relations=
            kept_relations,
        assertions=
            kept_assertions,
        stats={
            "operation":
                "purge_kz_hydro_registry_v14_5p3",
            "removed_entities":
                len(removed_entity_ids),
            "removed_relations":
                len(all_relations)
                - len(kept_relations),
            "removed_assertions":
                len(all_assertions)
                - len(kept_assertions),
        },
    )

    return {
        "removed_entities":
            len(removed_entity_ids),
        "detached_source_refs":
            detached_source_refs,
        "removed_relations":
            len(all_relations)
            - len(kept_relations),
        "removed_assertions":
            len(all_assertions)
            - len(kept_assertions),
    }


def build_preview(rows: list[dict]) -> dict:
    preview = {
        "scope_rows": len(rows),
        "rows_with_coordinates": 0,
        "rows_without_coordinates": 0,
        "station_name_quality": {},
        "phone_parse_warnings": 0,
        "rows_with_workforce": 0,
        "rows_without_workforce": 0,
        "workforce_rows_with_warnings": 0,
        "female_jobs_known": 0,
        "male_jobs_known": 0,
        "total_jobs_derived": 0,
        "tariff_rows": 0,
        "tariff_rows_with_warnings": 0,
        "regions": {},
        "records": [],
    }

    for row in rows:
        coords = parse_coordinates(row.get("Координаты"))
        if coords["latitude"] is not None:
            preview["rows_with_coordinates"] += 1
        else:
            preview["rows_without_coordinates"] += 1

        region = normalize_region(row.get("Регион"))
        preview["regions"][region or "UNKNOWN"] = preview["regions"].get(region or "UNKNOWN", 0) + 1

        station_name, label_quality = explicit_station_name(
            row.get("Наименование организации"), row.get("Контакты"), row["_source_row"]
        )
        preview["station_name_quality"][label_quality] = preview["station_name_quality"].get(label_quality, 0) + 1

        phones, phone_warnings = extract_phones_with_warnings(row.get("Контакты"))
        preview["phone_parse_warnings"] += len(phone_warnings)

        workforce = extract_workforce_metrics(row, station_name_quality=label_quality)
        tariff = extract_tariff_metric(row)

        if workforce["source_has_workforce"]:
            preview["rows_with_workforce"] += 1
        else:
            preview["rows_without_workforce"] += 1
        if workforce["quality_flags"]:
            preview["workforce_rows_with_warnings"] += 1
        if workforce["female_jobs"] is not None:
            preview["female_jobs_known"] += workforce["female_jobs"]
        if workforce["male_jobs"] is not None:
            preview["male_jobs_known"] += workforce["male_jobs"]
        if workforce["total_jobs"] is not None:
            preview["total_jobs_derived"] += workforce["total_jobs"]
        if tariff["tariff_value_raw"] is not None:
            preview["tariff_rows"] += 1
        if tariff["quality_flags"]:
            preview["tariff_rows_with_warnings"] += 1

        preview["records"].append({
            "source_row": row["_source_row"],
            "organization": row.get("Наименование организация") or row.get("Наименование организации"),
            "bin": row.get("БИН"),
            "station_name": station_name,
            "station_name_quality": label_quality,
            "region": region,
            "district": normalize_district(row.get("Район")),
            "capacity_mw": _float(row.get("Суммарная установленная мощность (МВт)")),
            "commissioning_year": _int(row.get("Год ввода в эксплуатацию")),
            "phones": phones,
            "phone_parse_warnings": phone_warnings,
            "emails": extract_emails(row.get("Email")),
            "workforce": workforce,
            "tariff": tariff,
            "generation_cells": extract_generation_cells(row),
            **coords,
        })

    return preview

def integrate(
    path: str | Path,
    *,
    apply: bool,
    rebuild_source: bool = False,
) -> dict:
    rows = read_registry(
        path
    )

    preview = build_preview(
        rows
    )

    if not apply:
        return preview

    purge_result = None

    if rebuild_source:
        from src.dwh.hydro_registry import (
            purge_hydro_registry_projection,
        )

        dwh_purge = (
            purge_hydro_registry_projection()
        )
        canonical_purge = (
            purge_source_canonical()
        )

        purge_result = {
            "dwh":
                dwh_purge,
            "canonical":
                canonical_purge,
        }

    registry = EntityRegistry()
    store = SemanticStore()

    relations = {
        relation.relation_id:
            relation
        for relation
        in store.load_relations()
    }

    assertions = {
        assertion.assertion_id:
            assertion
        for assertion
        in store.load_assertions()
    }

    country, _ = (
        registry.get_or_create(
            raw_name="Kazakhstan",
            entity_type="country",
            region=None,
            asset_id=
                f"local:{SOURCE_NAME}",
            source_name=
                SOURCE_NAME,
            evidence_ids=[],
            identity_name=
                "Kazakhstan",
            metadata_updates={
                "source_name":
                    SOURCE_NAME,
            },
        )
    )

    source_records = []
    seen_station_entity_ids = {}

    for row, record in zip(
        rows,
        preview["records"],
    ):
        source_row = row[
            "_source_row"
        ]

        region_name = record[
            "region"
        ]

        district = record[
            "district"
        ]

        org_raw = clean(
            row.get(
                "Наименование организации"
            )
        )

        org_name, org_name_notes = (
            normalize_organization_name(
                org_raw
            )
        )

        bin_value = normalize_bin(
            row.get("БИН")
        )

        admin_address = (
            administrative_address(
                region_name,
                district,
            )
        )

        org_metadata = {
            "source_name":
                SOURCE_NAME,
            "bin":
                bin_value,
            "phone":
                "; ".join(
                    record["phones"]
                ),
            "phones":
                record["phones"],
            "phone_parse_warnings":
                record[
                    "phone_parse_warnings"
                ],
            "email":
                "; ".join(
                    record["emails"]
                ),
            "emails":
                record["emails"],
            "administrative_address":
                admin_address,
            "postal_address":
                None,
            "region":
                region_name,
            "district":
                district,
            "source_sheet":
                SHEET_NAME,
            "source_row":
                source_row,
            "registry_name_notes":
                org_name_notes,
        }

        # IMPORTANT: identity_name is human-readable. BIN is metadata,
        # not the canonical display name.
        organization, _ = (
            registry.get_or_create(
                raw_name=org_raw,
                entity_type=
                    "organization",
                region=region_name,
                asset_id=(
                    f"local:{SOURCE_NAME}:"
                    f"{source_row}"
                ),
                source_name=
                    SOURCE_NAME,
                evidence_ids=[],
                identity_name=
                    org_name,
                metadata_updates=
                    org_metadata,
            )
        )

        region_entity, _ = (
            registry.get_or_create(
                raw_name=region_name,
                entity_type="region",
                region=None,
                asset_id=(
                    f"local:{SOURCE_NAME}:"
                    f"{source_row}"
                ),
                source_name=
                    SOURCE_NAME,
                evidence_ids=[],
                identity_name=
                    region_name,
                metadata_updates={
                    "source_name":
                        SOURCE_NAME,
                },
            )
        )

        station_metadata = {
            "source_name":
                SOURCE_NAME,
            "source_sheet":
                SHEET_NAME,
            "source_row":
                source_row,
            "registry_bin":
                bin_value,
            "organization_name":
                org_name,
            "organization_entity_id":
                organization.entity_id,
            "phone":
                "; ".join(
                    record["phones"]
                ),
            "phones":
                record["phones"],
            "phone_parse_warnings":
                record[
                    "phone_parse_warnings"
                ],
            "email":
                "; ".join(
                    record["emails"]
                ),
            "emails":
                record["emails"],
            "administrative_address":
                admin_address,
            "postal_address":
                None,
            "region":
                region_name,
            "district":
                district,
            "hydropower_type":
                clean(
                    row.get(
                        "Тип ГЭС"
                    )
                )
                or None,
            "commissioning_year":
                record[
                    "commissioning_year"
                ],
            "capacity_mw":
                record[
                    "capacity_mw"
                ],
            "latitude":
                record["latitude"],
            "longitude":
                record["longitude"],
            "coordinate_variants":
                record[
                    "coordinate_variants"
                ],
            "coordinate_quality":
                record[
                    "coordinate_quality"
                ],
            "raw_coordinates":
                record[
                    "raw_coordinates"
                ],
            "coordinate_crs":
                (
                    "EPSG:4326"
                    if record[
                        "coordinate_variants"
                    ]
                    else None
                ),
            "wkt":
                (
                    "POINT("
                    f"{record['longitude']} "
                    f"{record['latitude']}"
                    ")"
                    if (
                        record[
                            "latitude"
                        ]
                        is not None
                        and record[
                            "longitude"
                        ]
                        is not None
                    )
                    else None
                ),
            "map_ready":
                (
                    record[
                        "latitude"
                    ]
                    is not None
                    and record[
                        "longitude"
                    ]
                    is not None
                ),
            "station_name_quality":
                record[
                    "station_name_quality"
                ],
            "source_contact_text":
                clean(
                    row.get(
                        "Контакты"
                    )
                ),
            "source_email_text":
                clean(
                    row.get("Email")
                ),
        }

        # IMPORTANT: human station label is the canonical identity label.
        # Rows without a proper station name already carry a transparent
        # "[строка реестра N]" suffix, so they remain distinct without
        # polluting canonical_name with BIN|...|row internals.
        station, _ = (
            registry.get_or_create(
                raw_name=record[
                    "station_name"
                ],
                entity_type=
                    "hydropower_plant",
                region=region_name,
                asset_id=(
                    f"local:{SOURCE_NAME}:"
                    f"{source_row}"
                ),
                source_name=
                    SOURCE_NAME,
                evidence_ids=[],
                identity_name=record[
                    "station_name"
                ],
                metadata_updates=
                    station_metadata,
            )
        )

        if (
            station.entity_id
            in seen_station_entity_ids
        ):
            previous_row = (
                seen_station_entity_ids[
                    station.entity_id
                ]
            )
            raise RuntimeError(
                "Station identity collision after "
                "canonical resolution: "
                f"rows {previous_row} and {source_row} "
                f"resolved to {station.entity_id} "
                f"({station.canonical_name!r}). "
                "Import aborted before DWH synchronization."
            )

        seen_station_entity_ids[
            station.entity_id
        ] = source_row

        source_text = json.dumps(
            {
                key:
                    value
                for key, value
                in row.items()
                if not key.startswith(
                    "_"
                )
            },
            ensure_ascii=False,
            default=str,
        )

        _upsert_relation(
            relations,
            assertions,
            subject_entity_id=
                station.entity_id,
            predicate=
                "LOCATED_IN",
            object_entity_id=
                region_entity.entity_id,
            source_row=
                source_row,
            source_text=
                source_text,
        )

        _upsert_relation(
            relations,
            assertions,
            subject_entity_id=
                region_entity.entity_id,
            predicate=
                "PART_OF",
            object_entity_id=
                country.entity_id,
            source_row=
                source_row,
            source_text=
                source_text,
        )

        _upsert_relation(
            relations,
            assertions,
            subject_entity_id=
                station.entity_id,
            predicate=
                "REGISTERED_TO",
            object_entity_id=
                organization.entity_id,
            source_row=
                source_row,
            source_text=
                source_text,
        )

        source_records.append({
            **record,
            "station_entity_id":
                station.entity_id,
            "organization_entity_id":
                organization.entity_id,
            "organization_name":
                org_name,
            "administrative_address":
                admin_address,
            "raw_row": {
                key:
                    value
                for key, value
                in row.items()
                if not key.startswith(
                    "_"
                )
            },
        })

    if (
        len(seen_station_entity_ids)
        != len(rows)
    ):
        raise RuntimeError(
            "Expected one canonical HPP per scoped source row. "
            f"rows={len(rows)}, "
            f"unique_station_entities={len(seen_station_entity_ids)}"
        )

    registry.save()

    store.save(
        relations=list(
            relations.values()
        ),
        assertions=list(
            assertions.values()
        ),
        stats={
            "operation":
                "kz_hydro_registry_v14_5p3",
            "scope_rows":
                len(rows),
            "unique_station_entities":
                len(
                    seen_station_entity_ids
                ),
            "source":
                str(path),
        },
    )

    from src.dwh.hydro_registry import (
        sync_hydro_registry,
    )
    from src.dwh.energy_assets import (
        sync_energy_assets,
    )

    energy_result = (
        sync_energy_assets()
    )

    registry_result = (
        sync_hydro_registry(
            source_records
        )
    )

    return {
        **preview,
        "status":
            "APPLIED",
        "purge":
            purge_result,
        "unique_station_entities":
            len(
                seen_station_entity_ids
            ),
        "energy_dwh":
            energy_result,
        "registry_dwh":
            registry_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Import Kazakhstan renewable-energy registry "
            "hydropower rows across all Kazakhstan regions."
        )
    )

    parser.add_argument(
        "path",
    )

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    parser.add_argument(
        "--rebuild-source",
        action="store_true",
        help=(
            "Purge the previous V14.5P source projection "
            "from canonical/DWH state before applying. "
            "Use this once to repair the already imported P/P.2 data."
        ),
    )

    args = parser.parse_args()

    if (
        args.rebuild_source
        and not args.apply
    ):
        parser.error(
            "--rebuild-source requires --apply"
        )

    result = integrate(
        args.path,
        apply=args.apply,
        rebuild_source=
            args.rebuild_source,
    )

    printable = {
        key:
            value
        for key, value
        in result.items()
        if key != "records"
    }

    print(
        json.dumps(
            printable,
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )

    print()
    print(
        "Preview / imported records:"
    )

    for record in result[
        "records"
    ]:
        warnings = (
            len(
                record[
                    "phone_parse_warnings"
                ]
            )
        )

        print(
            f"row={record['source_row']} | "
            f"{record['station_name']} | "
            f"{record['region']} | "
            f"{record['district']} | "
            f"{record['capacity_mw']} MW | "
            f"phones={len(record['phones'])} | "
            f"phone_warnings={warnings} | "
            f"emails={len(record['emails'])} | "
            f"coords={record['coordinate_quality']} | "
            f"name_quality={record['station_name_quality']}"
        )


if __name__ == "__main__":
    main()
