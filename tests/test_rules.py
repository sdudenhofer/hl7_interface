"""The rules that decide whether a message is valid."""

import pytest
from conftest import VALID

from generate_data import ADT_EVENTS, generate_message
from interface import parse_message


def problems(text: str) -> list[str]:
    return parse_message(text)[2]


def test_valid_message():
    segments, info, found = parse_message(VALID)
    assert found == []
    assert info == {"message_type": "ADT^A01^ADT_A01", "control_id": "42"}
    assert [fields[0] for _, fields in segments] == ["MSH", "EVN", "PID"]
    assert segments[2][1][5] == "Hansen^Jessica"  # PID-5


@pytest.mark.parametrize("ending", ["\r", "\n", "\r\n"])
def test_line_endings(ending):
    segments, _, found = parse_message(VALID.replace("\r", ending) + ending)
    assert found == []
    assert [number for number, _ in segments] == [1, 2, 3]


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("EVN|A01|20261227120000\r", "", "Missing EVN segment"),
        ("PID|1||77^^^EPIC^MR||Hansen^Jessica\r", "", "Missing PID segment"),
        ("|42|", "||", "Message control ID (MSH-10) is missing"),
        ("|ADT^A01^ADT_A01|", "||", "Message type (MSH-9) is missing"),
        ("Hansen^", "Hansen\r^", "Line 4 is not an HL7 segment"),
        ("EVN|", "evn|", "Line 2 is not an HL7 segment"),
        ("PID|", "PIDX|", "Line 3 is not an HL7 segment"),
    ],
)
def test_broken_message(old, new, problem):
    assert old in VALID
    assert problem in problems(VALID.replace(old, new, 1))


@pytest.mark.parametrize("text", ["", "\r\n\r\n", "  "])
def test_empty_file(text):
    assert problems(text) == ["File is empty"]


@pytest.mark.parametrize("text", ["hello", "PID|1\r" + VALID, "MSH"])
def test_must_start_with_header(text):
    assert problems(text) == ["File does not start with an MSH segment"]


def test_only_one_message_per_file():
    assert problems(VALID + VALID) == ["File contains more than one message"]


def test_all_problems_are_reported():
    assert problems("MSH|^~\\&|||||bad||ADT^A01||D|2.5\r") == [
        "Missing EVN segment",
        "Missing PID segment",
        "Message timestamp (MSH-7) is missing or invalid",
        "Message control ID (MSH-10) is missing",
    ]


@pytest.mark.parametrize("value", ["2026", "20261227", "202612271200", "20261227120000.1234", "20261227120000-0600"])
def test_valid_timestamps(value):
    assert problems(VALID.replace("20261227120000", value, 1)) == []


@pytest.mark.parametrize("value", ["", "202", "2026122", "2026-12-27", "<bound method>", "20261227120000Z"])
def test_invalid_timestamps(value):
    assert problems(VALID.replace("20261227120000", value, 1)) == ["Message timestamp (MSH-7) is missing or invalid"]


def test_newer_encoding_characters():
    assert problems(VALID.replace("^~\\&", "^~\\&#")) == []


@pytest.mark.parametrize("value", ["", "^~", "ABCD"])
def test_invalid_encoding_characters(value):
    assert problems(VALID.replace("^~\\&", value)) == ["Encoding characters (MSH-2) are missing or invalid"]


def test_old_double_separator_format_is_rejected():
    text = "MSH||^~|&||EPIC||EPICADT||SMS||SMSADT||20261227120000||X||ADT^A04||5||D||2.5\nEVN||1\nPID||1\n"
    assert problems(text) == ["Encoding characters (MSH-2) are missing or invalid"]


def test_other_message_types_do_not_need_evn_or_pid():
    header = VALID.split("\r")[0].replace("ADT^A01^ADT_A01", "ORU^R01^ORU_R01")
    assert problems(header + "\rOBX|1|NM|GLU||5\r") == []


def test_generated_messages_are_valid():
    seen = set()
    for _ in range(300):
        _, info, found = parse_message(generate_message())
        assert found == []
        seen.add(info["message_type"].split("^")[1])
    assert seen == set(ADT_EVENTS)
