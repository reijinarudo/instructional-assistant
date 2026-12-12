import os
import time

from conftest import make_docx, make_pdf

from instructional_assistant.library import (
    DocumentLibrary,
    chunk_text,
    describe_sources,
    extract_pages,
    tokenize,
)


def build(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    make_pdf(
        docs / "Conveyor Lab Procedure Rev C 2026-08.pdf",
        [
            "Lab 4 conveyor startup.\nBefore power-up, confirm the emergency stop circuit is wired to input I0.0.\nTorque the terminal screws to the value on the module label.",
            "Shutdown procedure.\nStop the conveyor from the HMI, then open the main disconnect.\nWait 5 minutes for the drive DC link to discharge before touching terminals.",
        ],
        title="Conveyor Lab Procedure",
    )
    make_docx(docs / "Course notes.docx", ["Grading: labs count for 40 percent of the final grade.", "Office hours are Thursday afternoons."])
    (docs / "glossary.md").write_text("# Glossary\nPROFINET: an industrial Ethernet standard for automation.\n", encoding="utf-8")
    (docs / "image.png").write_bytes(b"not a document")
    return docs


def test_extract_pdf_pages_and_title(tmp_path):
    docs = build(tmp_path)
    pages, title = extract_pages(docs / "Conveyor Lab Procedure Rev C 2026-08.pdf")
    assert title == "Conveyor Lab Procedure"
    assert [p for p, _ in pages] == [1, 2]
    assert "emergency stop" in pages[0][1]


def test_chunking_keeps_all_text_and_respects_size():
    text = ("Sentence number %d is here. " * 200) % tuple(range(200))
    chunks = chunk_text(text, size=300, overlap=50)
    assert all(len(c) <= 300 for c in chunks)
    assert "Sentence number 0 " in chunks[0] and "Sentence number 199" in chunks[-1]


def test_tokenize_keeps_technical_terms():
    assert "i0.0" in tokenize("Which input is I0.0?")
    assert "what" not in tokenize("What is PROFINET")


def test_search_finds_page_and_cites_source(tmp_path, isolated_profile):
    docs = build(tmp_path)
    lib = DocumentLibrary(docs, isolated_profile / "data", embedder=None)
    status = lib.refresh()
    assert status.documents == 3  # the .png is ignored
    hits = lib.search("How long should I wait for the DC link to discharge?")
    assert hits, "expected a match"
    assert hits[0].doc_name.startswith("Conveyor Lab Procedure")
    assert hits[0].page == 2
    sources = describe_sources(hits)
    assert sources[0]["label"].endswith("page 2")
    assert sources[0]["modified"]  # file date is carried for revision checks


def test_search_returns_nothing_for_unrelated_question(tmp_path, isolated_profile):
    docs = build(tmp_path)
    lib = DocumentLibrary(docs, isolated_profile / "data", embedder=None)
    lib.refresh()
    assert lib.search("What is the capital of Australia?") == []


def test_reindex_picks_up_changed_and_deleted_files(tmp_path, isolated_profile):
    docs = build(tmp_path)
    lib = DocumentLibrary(docs, isolated_profile / "data", embedder=None)
    lib.refresh()
    (docs / "glossary.md").unlink()
    notes = docs / "safety.txt"
    notes.write_text("Lockout tagout: every student applies a personal lock to the disconnect.", encoding="utf-8")
    status = lib.refresh()
    assert status.documents == 3
    assert lib.search("lockout tagout personal lock")[0].doc_name == "safety.txt"
    assert lib.search("PROFINET industrial Ethernet") == []

    time.sleep(0.05)
    notes.write_text("Lockout tagout now uses group lock boxes.", encoding="utf-8")
    os.utime(notes, None)
    lib.refresh()
    assert "group lock boxes" in lib.search("lockout tagout group lock")[0].text


def test_index_lives_in_user_profile(tmp_path, isolated_profile):
    docs = build(tmp_path)
    lib = DocumentLibrary(docs, isolated_profile / "data", embedder=None)
    assert str(lib.db_path).startswith(str(isolated_profile / "data"))
    assert not any(p.suffix == ".sqlite" for p in docs.iterdir())
