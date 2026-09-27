from pathlib import Path
from zipfile import ZipFile

from src.core.enums import AssetFormat, SourceOrigin
from src.ingestion.format_detector import FormatDetector
from src.ingestion.models import SourceAsset
from src.parsers.documents.docx_parser import DOCXParser
from src.sources.automatic.downloader import CONTENT_TYPE_EXTENSIONS, _safe_filename


DOCUMENT_XML = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body><w:p><w:r><w:t>Bulletin</w:t></w:r></w:p>
  <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Station</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Level</w:t></w:r></w:p></w:tc></w:tr>
  <w:tr><w:tc><w:p><w:r><w:t>Ile - Dobyn</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>248</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
  </w:body>
</w:document>'''


def test_docx_is_not_classified_as_generic_zip(tmp_path):
    path = tmp_path / "bulletin.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", DOCUMENT_XML)

    detected = FormatDetector().detect(path)
    assert detected.format == AssetFormat.DOCX

    asset = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename=path.name,
        input_path=str(path),
        stored_path=str(path),
        detected_format=AssetFormat.DOCX,
    )
    document = DOCXParser().extract(asset)
    assert document.text_blocks[0].text == "Bulletin"
    assert document.tables[0].columns == ["Station", "Level"]
    assert document.tables[0].rows[0][1].raw_value == "248"


def test_url_encoded_download_filename_is_decoded_and_bounded():
    encoded = "%D0%9A%D0%B0%D1%80%D1%82%D0%B0%20" * 20 + ".pdf"
    filename = _safe_filename(encoded)
    assert filename.endswith(".pdf")
    assert len(filename) <= 120
    assert "%D0" not in filename


def test_docx_content_type_preserves_docx_extension_before_magic_detection():
    assert CONTENT_TYPE_EXTENSIONS[
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ] == ".docx"


def test_binary_doc_is_not_misclassified_as_xls(tmp_path):
    path = tmp_path / "capacity.doc"
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 32)
    assert FormatDetector().detect(path).format == AssetFormat.DOC
