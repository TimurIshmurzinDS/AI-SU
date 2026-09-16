from src.sources.connectors.public_hydro_facts import extract_records


def _document(text: str) -> dict:
    return {"text_blocks": [{"block_id": "block-1", "text": text}]}


def test_samruk_annual_generation_keeps_source_and_year():
    text = ("В 2024 году Мойнакская ГЭС впервые за последние 5 лет выработала "
            "свыше 1 млрд кВтч (1,07 млрд кВтч) электроэнергии.")
    records = extract_records(_document(text), "samruk-energy-hydro",
                              source_asset_id="asset-1", source_sha256="abc",
                              source_url="https://samruk-energy.kz/example")
    assert len(records) == 1
    assert records[0]["subject_label"] == "Мойнакская ГЭС"
    assert records[0]["normalized_value_kWh"] == 1_070_000_000
    assert records[0]["canonical_entity_id"] is None
    assert records[0]["source_excerpt"] == text


def test_korem_offer_is_not_claimed_as_generation_or_winner():
    text = "ТОО «QazQuat». Установленная мощность проекта составляет 2,4 МВт, аукционная цена — 40,80 тг/кВт·ч (без НДС);"
    records = extract_records(_document(text), "korem-hydro-auctions",
                              source_asset_id="asset-2", source_sha256="def",
                              source_url="https://www.korem.kz/example")
    assert len(records) == 1
    assert records[0]["capacity_MW"] == 2.4
    assert records[0]["auction_price_KZT_per_kWh"] == 40.8
    assert records[0]["status"] == "REPORTED_OFFER"


def test_korem_award_requires_explicit_winner_heading_before_offer():
    document = {"text_blocks": [
        {"block_id": "heading", "text": "По итогам аукционных торгов победителями признаны:"},
        {"block_id": "winner", "text": "ТОО «QazQuat». Установленная мощность проекта составляет 2,4 МВт, аукционная цена — 40,80 тг/кВт·ч (без НДС);"},
    ]}
    records = extract_records(document, "korem-hydro-auctions",
                              source_asset_id="asset-2", source_sha256="def",
                              source_url="https://www.korem.kz/example")
    assert len(records) == 1
    assert records[0]["record_type"] == "HYDRO_AUCTION_AWARD"
    assert records[0]["status"] == "REPORTED_WINNER"
