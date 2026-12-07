from scripts.index_annual_station_notes import bind_note, split_notes, qualifiers

def test_identity_requires_label_and_explicit_year_agreement():
    proof={'ordinal':'7','station_label':'р. Турген – с. Таутурген'}
    assert bind_note('7. р. Турген – с. Таутурген. 01-31.12 наблюдения односрочные.',proof,2001)
    assert not bind_note('7. р. Турген – другой пост. наблюдения односрочные.',proof,2001)
    assert not bind_note('7. р. Турген – с. Таутурген, 2000 г. наблюдения односрочные.',proof,2001)
    assert not bind_note('71. р. Турген – с. Таутурген. наблюдения односрочные.',proof,2001)

def test_page_continuations_and_grouped_ordinals_are_not_guessed():
    text='Общее пояснение.\n7. р. Турген – с. Таутурген. Наблюдения\nодносрочные.\n8 а,б. р. Иле – пост. Другое.'
    chunks=split_notes(text)
    assert len(chunks)==3
    assert 'односрочные' in chunks[1][2]
    assert not bind_note(chunks[2][2],{'ordinal':'8','station_label':'р. Иле – пост'},2001)

def test_qualifiers_preserve_full_clause_no_inferred_date():
    found=qualifiers('01.01-31.03 наблюдения односрочные. Расходы интерполированы.')
    assert {x['kind'] for x in found}=={'ONCE_DAILY_OBSERVATIONS','INTERPOLATION'}
    assert all(x['period_start'] is None and x['period_end'] is None for x in found)
