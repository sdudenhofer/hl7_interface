"""Custom mappings: reading values from a message and managing the mappings."""

import pytest
from conftest import VALID, wait_for_file

from interface import parse_message
from mappings import MappingError, Mappings, extract, parse_mapping

MESSAGE = (
    "MSH|^~\\&|EPIC|EPICADT|SMS|SMSADT|20261227120000||ORU^R01|42|D|2.5\r"
    "PID|1||77^^^EPIC&1.2&ISO^MR~88^^^LAB||O\\T\\Neil^Ann||19600207|F\r"
    "OBX|1|NM|GLU||5\r"
    "OBX|2|NM|NA||\r"
    "OBX|3|TX|NOTE||a\\E\\S\\E\\b\r"
)


def values(source: str, message: str = MESSAGE) -> list[str]:
    segments, _, problems = parse_message(message)
    assert problems == []
    return extract([(fields[0], fields[1:]) for _, fields in segments], source)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("PID-8", ["F"]),
        ("PID-5.2", ["Ann"]),
        ("PID-5.1", ["O&Neil"]),
        ("PID-5.9", []),
        ("PID-7.1", ["19600207"]),
        ("PID-3.1", ["77", "88"]),
        ("PID-3.4.1", ["EPIC", "LAB"]),
        ("PID-3.4.3", ["ISO"]),
        ("PID-99", []),
        ("PV1-2", []),
        ("OBX-5", ["5", "a\\S\\b"]),
        ("MSH-1", ["|"]),
        ("MSH-2", ["^~\\&"]),
        ("MSH-3", ["EPIC"]),
        ("MSH-9.2", ["R01"]),
    ],
)
def test_extract(source, expected):
    assert values(source) == expected


def test_extract_uses_the_separators_of_the_message():
    message = "MSH|*~\\&|EPIC||||20261227120000||ORU*R01|42|D|2.5\rPID|1||||O^Neil*Ann\r"
    assert values("PID-5.1", message) == ["O^Neil"]


def test_input_is_tidied():
    mapping = parse_mapping("  Patient   sex ", " pid-8 ", "M = Male\n\n F=Female = F \n")
    assert (mapping.name, mapping.source) == ("Patient sex", "PID-8")
    assert mapping.translations == {"M": "Male", "F": "Female = F"}


@pytest.mark.parametrize(
    ("name", "source", "translations", "error"),
    [
        (" ", "PID-8", "", "name needs"),
        ("x" * 65, "PID-8", "", "name needs"),
        ("Sex", "PID", "", "must look like"),
        ("Sex", "PID-0", "", "must look like"),
        ("Sex", "PID-1.2.3.4", "", "must look like"),
        ("Sex", "PID-8", "M = Male\nF", "line 2"),
        ("Sex", "PID-8", "M =", "line 1"),
        ("Sex", "PID-8", "M = Male\nM = Man", "more than one translation for M"),
    ],
)
def test_invalid_input(name, source, translations, error):
    with pytest.raises(MappingError, match=error):
        parse_mapping(name, source, translations)


def save(client, name, source, translations="", original=""):
    data = {"name": name, "source": source, "translations": translations, "original": original}
    return client.post("/mappings", data=data)


def names(client) -> list[str]:
    return [mapping.name for mapping in client.app.state.mappings.all()]


def test_mapped_data(client, receive):
    receive("a.txt", MESSAGE)
    file = wait_for_file(client, "processed")
    query = {"filename": "a.txt", "received_at": file["received_at"]}
    assert client.get("/api/files/mapped", params=query).json() == []

    # Mappings also apply to files that were received before.
    assert save(client, "Sex", "PID-8", "F = Female").status_code == 200
    assert save(client, "Room", "PV1-3.2").status_code == 200
    assert client.get("/api/files/mapped", params=query).json() == [
        {"name": "Room", "source": "PV1-3.2", "values": []},
        {"name": "Sex", "source": "PID-8", "values": ["Female"]},
    ]
    assert client.get("/api/files/mapped", params=query | {"filename": "b.txt"}).status_code == 404


def test_failed_file_has_no_mapped_data(client, receive):
    receive("bad.txt", VALID.replace("|42|", "||"))
    file = wait_for_file(client, "failed")
    query = {"filename": "bad.txt", "received_at": file["received_at"]}
    assert client.get("/api/files/mapped", params=query).status_code == 404


def test_edit_and_remove(client):
    save(client, "Sex & gender", "PID-8", "F = Female")
    page = client.get("/mappings", params={"edit": "Sex & gender"}).text
    assert "F = Female</textarea>" in page
    assert "/mappings?edit=Sex%20%26%20gender" in page

    assert save(client, "sex", "PID-8.1", original="Sex & gender").status_code == 200
    assert save(client, "sex", "PID-8", original="sex").status_code == 200
    [mapping] = client.app.state.mappings.all()
    assert (mapping.name, mapping.source, mapping.translations) == ("sex", "PID-8", {})

    assert client.post("/mappings", data={"action": "remove", "name": "sex"}).status_code == 200
    assert names(client) == []


def test_refused_changes(client):
    save(client, "Sex", "PID-8")
    save(client, "Name", "PID-5")
    duplicate = save(client, "SEX", "PID-9", "<b> = typed")
    assert duplicate.status_code == 400
    assert "already a mapping called SEX" in duplicate.text
    assert "&lt;b&gt; = typed</textarea>" in duplicate.text  # what was typed is kept
    assert save(client, "Sex", "PID-5", original="Name").status_code == 400
    assert save(client, "New", "PID-5", original="Gone").status_code == 400
    assert client.post("/mappings", data={"action": "remove", "name": "Gone"}).status_code == 400
    assert client.get("/mappings", params={"edit": "Gone"}).status_code == 404
    assert names(client) == ["Name", "Sex"]


def test_mappings_survive_a_restart(hl7):
    Mappings(hl7.db).save(parse_mapping("Sex", "PID-8", "M = Male"))
    [mapping] = Mappings(hl7.db).all()
    assert mapping.translations == {"M": "Male"}
