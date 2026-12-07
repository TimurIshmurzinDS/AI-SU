"""Explicit database inventory belongs to Data Digest, not water analysis."""
import re


def is_database_inventory(question: str) -> bool:
    q=' '.join(question.casefold().replace('ё','е').split())
    database=bool(re.search(r'\b(?:бд|dwh|database|db)\b|баз[аыуе] данных|датасет|dataset|каталог данных',q))
    inventory=bool(re.search(r'инвентар|перечисл|список таблиц|какие таблицы|сколько (?:таблиц|записей|объектов)|состав|inventory|schema|list tables|dataset profile',q))
    # Requests to use the database for substantive water analysis are not
    # inventories just because the storage system is mentioned.
    analysis=bool(re.search(r'расход|уровн|динамик|изменени|водной статистик|водную статистик|discharge|water level',q))
    return database and inventory and not analysis
