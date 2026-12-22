from io import BytesIO
import pytest
from anvay.files import OCR, parse, entries
from anvay.fixtures import document, fixture, SAMPLES
from anvay.domain import normalize
from anvay.benchmark import crowd, evaluate


@pytest.mark.parametrize("r", fixture("903"))
def test_unseen_pdf(r):
    row = dict(r, id="NEW-53321")
    if "amount" in row:
        row["amount"] = "783.14"
    doc = parse("unrelated.pdf", document("Source record", row))
    assert entries([doc]) == [normalize(row)]
    assert doc["rows"][0]["where"].startswith("Page 1")


@pytest.mark.skipif(not OCR, reason="Optional OCR group absent")
@pytest.mark.parametrize("fmt", ["PNG", "PDF"])
def test_scan(fmt):
    import pypdfium2 as pdfium

    src = pdfium.PdfDocument(str(SAMPLES / "charge-100.pdf"))
    img = src[0].render(scale=2).to_pil().convert("RGB")
    src.close()
    buf = BytesIO()
    img.save(buf, fmt, resolution=144)
    doc = parse("scan." + fmt.lower(), buf.getvalue())
    assert doc["method"] == "OCR"
    assert "100.00" in doc["rows"][0]["quote"]
    assert "901" in doc["rows"][0]["quote"]
    assert entries([doc])[0].amount == 10000


def test_benchmark(tmp_path):
    result = evaluate(300, 417, tmp_path, crowds=())
    assert result["count"] == sum(result["distribution"].values())
    assert result["engine"]["Ambiguity deferred"] == "100.00%"
    assert all(
        x not in (tmp_path / "records.json").read_text()
        for x in ["scenario", "truth", "gap", "ambiguous"]
    )


@pytest.mark.parametrize("books", [90, 12])
def test_shared_buyers_do_not_silence_the_engine(books):
    result = crowd(1500, 417, books)
    assert result["engine"]["Referenced payments matched"] == "100.00%"
    assert float(result["engine"]["Link recall"][:-1]) > 60
    assert float(result["engine"]["Link recall"][:-1]) > float(
        result["baseline"]["Link recall"][:-1]
    )
