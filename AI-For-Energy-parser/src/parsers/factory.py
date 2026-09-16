from src.parsers.registry import ParserRegistry
from src.parsers.tabular.excel_parser import ExcelParser
from src.parsers.tabular.csv_parser import CSVParser
from src.parsers.structured.json_parser import JSONParser
from src.parsers.structured.xml_parser import XMLParser
from src.parsers.documents.html_parser import HTMLParser
from src.parsers.documents.pdf_parser import PDFParser
from src.parsers.documents.text_parser import TextParser
from src.parsers.documents.docx_parser import DOCXParser
from src.parsers.documents.image_parser import ImageParser
from src.parsers.geo.geojson_parser import GeoJSONParser
from src.parsers.archive.zip_parser import ZipParser


def build_default_registry() -> ParserRegistry:
    registry = ParserRegistry()
    for parser in [
        ExcelParser(),
        CSVParser(),
        JSONParser(),
        XMLParser(),
        HTMLParser(),
        PDFParser(),
        DOCXParser(),
        TextParser(),
        ImageParser(),
        GeoJSONParser(),
        ZipParser(),
    ]:
        registry.register(parser)
    return registry
