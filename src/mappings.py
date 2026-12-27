"""Custom mappings: names for positions in a message, such as "Last name" for PID-5.1, managed on the Mappings page.

They are applied when a file is viewed and nothing is stored, so changes also apply to files received earlier.
"""

import json
import re
import threading
from dataclasses import dataclass
from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Form, Request
from loguru import logger

from auth import Text, require_admin
from pages import templates

MAX_NAME_LENGTH = 64
SOURCE = re.compile(r"([A-Z][A-Z0-9]{2})-([1-9][0-9]{0,2})(?:\.([1-9][0-9]{0,2}))?(?:\.([1-9][0-9]{0,2}))?")

SCHEMA = """
CREATE TABLE IF NOT EXISTS mappings (
    name VARCHAR PRIMARY KEY,
    source VARCHAR,      -- segment-field[.component[.subcomponent]], such as PID-5.1
    translations VARCHAR -- JSON object: value in the message -> value to show instead
);
"""

router = APIRouter()


class MappingError(Exception):
    """A problem to show to the person filling in the form."""


@dataclass(frozen=True)
class Mapping:
    name: str
    source: str
    translations: dict[str, str]

    @property
    def translations_text(self) -> str:
        return "\n".join(f"{code} = {meaning}" for code, meaning in self.translations.items())

    def apply(self, segments: list[tuple[str, list[str]]]) -> list[str]:
        return [self.translations.get(value, value) for value in extract(segments, self.source)]


def parse_translations(text: str) -> dict[str, str]:
    translations = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        code, separator, meaning = (part.strip() for part in line.partition("="))
        if not (code and separator and meaning):
            raise MappingError(f"Translation line {number} must look like M = Male.")
        if code in translations:
            raise MappingError(f"There is more than one translation for {code}.")
        translations[code] = meaning
    return translations


def parse_mapping(name: str, source: str, translations: str) -> Mapping:
    name, source = " ".join(name.split()), source.strip().upper()
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise MappingError(f"The name needs 1 to {MAX_NAME_LENGTH} characters.")
    if not SOURCE.fullmatch(source):
        raise MappingError("The HL7 field must look like PID-8, PID-5.1 or PID-3.4.1.")
    return Mapping(name, source, parse_translations(translations))


def extract(segments: list[tuple[str, list[str]]], source: str) -> list[str]:
    """The non-empty values at that position, one for each repetition of the segment and of the field.

    `segments` are the name and fields of each segment of a valid message, as stored in `hl7_segments`.
    """
    wanted, *numbers = SOURCE.fullmatch(source).groups()
    field, component, subcomponent = (int(number) if number else None for number in numbers)
    encoding_characters = segments[0][1][0]
    component_separator, repetition_separator, escape, subcomponent_separator = encoding_characters[:4]

    if wanted == "MSH":
        if field <= 2:  # these define the separators, so they can't be split by them
            return ["|" if field == 1 else encoding_characters]
        field -= 1  # the first separator is itself MSH-1

    def part(text: str, separator: str, number: int | None) -> str:
        if number is None:
            return text
        parts = text.split(separator)
        return parts[number - 1] if number <= len(parts) else ""

    # Separators that are part of the text itself are sent as escape sequences, such as \T\ for &.
    escaped = {
        "F": "|",
        "S": component_separator,
        "T": subcomponent_separator,
        "R": repetition_separator,
        "E": escape,
    }
    escape_sequence = re.compile(f"{re.escape(escape)}([FSTRE]){re.escape(escape)}")

    values = []
    for name, fields in segments:
        if name != wanted or field > len(fields):
            continue
        for repetition in fields[field - 1].split(repetition_separator):
            value = part(part(repetition, component_separator, component), subcomponent_separator, subcomponent)
            if value:
                values.append(escape_sequence.sub(lambda match: escaped[match[1]], value))
    return values


class Mappings:
    def __init__(self, db: duckdb.DuckDBPyConnection):
        # A separate connection, so the page doesn't wait for file processing.
        self.db = db.cursor()
        self.db.execute(SCHEMA)
        self.lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def all(self) -> list[Mapping]:
        with self.lock:
            rows = self.db.execute(
                "SELECT name, source, translations FROM mappings ORDER BY lower(name)"
            ).fetchall()
        return [Mapping(name, source, json.loads(translations)) for name, source, translations in rows]

    def get(self, name: str) -> Mapping:
        for mapping in self.all():
            if mapping.name == name:
                return mapping
        raise MappingError(f"There is no mapping called {name}.")

    def save(self, mapping: Mapping, original: str = "") -> None:
        """Add a mapping, or replace the one called `original`."""
        values = [mapping.name, mapping.source, json.dumps(mapping.translations)]
        with self.lock:
            # Names that only differ in case would be easy to mix up.
            if self.db.execute(
                "SELECT 1 FROM mappings WHERE lower(name) = lower(?) AND name <> ?", [mapping.name, original]
            ).fetchone():
                raise MappingError(f"There is already a mapping called {mapping.name}.")
            if not original:
                self.db.execute("INSERT INTO mappings VALUES (?, ?, ?)", values)
            elif not self.db.execute(
                "UPDATE mappings SET name = ?, source = ?, translations = ? WHERE name = ? RETURNING name",
                [*values, original],
            ).fetchall():
                raise MappingError(f"There is no mapping called {original}.")

    def remove(self, name: str) -> None:
        with self.lock:
            removed = self.db.execute("DELETE FROM mappings WHERE name = ? RETURNING name", [name]).fetchall()
        if not removed:
            raise MappingError(f"There is no mapping called {name}.")


def _mappings_page(request: Request, status: int = 200, **values):
    values |= {"mappings": request.app.state.mappings.all(), "max_name_length": MAX_NAME_LENGTH}
    return templates.TemplateResponse(request, "mappings.html", values, status)


@router.get("/mappings")
def mappings_page(request: Request, edit: str = ""):
    require_admin(request)
    if not edit:
        return _mappings_page(request)
    try:
        mapping = request.app.state.mappings.get(edit)
    except MappingError as e:
        return _mappings_page(request, 404, error=str(e))
    return _mappings_page(
        request,
        original=mapping.name,
        name=mapping.name,
        source=mapping.source,
        translations=mapping.translations_text,
    )


@router.post("/mappings")
def manage_mappings(
    request: Request,
    action: Annotated[Literal["save", "remove"], Form()] = "save",
    original: Text = "",
    name: Text = "",
    source: Text = "",
    translations: Text = "",
):
    require_admin(request)
    mappings, admin = request.app.state.mappings, request.state.user.username
    try:
        if action == "remove":
            mappings.remove(name)
            logger.info("{} removed mapping {}", admin, name)
            return _mappings_page(request, done=f"Removed {name}.")
        mapping = parse_mapping(name, source, translations)
        mappings.save(mapping, original)
    except MappingError as e:
        # Keep what was typed in the form.
        typed = {"original": original, "name": name, "source": source, "translations": translations}
        return _mappings_page(request, 400, error=str(e), **(typed if action == "save" else {}))
    logger.info("{} {} mapping {} ({})", admin, "changed" if original else "added", mapping.name, mapping.source)
    return _mappings_page(request, done=f"Saved {mapping.name}.")
