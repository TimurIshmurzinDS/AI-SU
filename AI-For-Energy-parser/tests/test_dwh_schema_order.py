from src.dwh.schema import MIGRATION_SQL, SCHEMA_SQL


def test_satellite_product_view_is_created_after_its_eo_tables():
    assert "CREATE OR REPLACE VIEW vw_satellite_products" not in SCHEMA_SQL
    table_position = MIGRATION_SQL.index("CREATE TABLE IF NOT EXISTS eo_derived_artifact")
    view_position = MIGRATION_SQL.index("CREATE OR REPLACE VIEW vw_satellite_products")
    assert table_position < view_position
