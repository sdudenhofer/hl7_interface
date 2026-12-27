"""Generates random ADT messages in standard HL7 v2.5 format."""

import datetime
import random

from faker import Faker

fake = Faker()

FIELD = "|"
COMPONENT = "^"
ENCODING_CHARACTERS = "^~\\&"
# HL7 ends every segment with a carriage return, not a newline.
SEGMENT_END = "\r"

# Trigger event -> message structure, as defined by HL7 v2.5
ADT_EVENTS = {
    "A01": "ADT_A01",
    "A02": "ADT_A02",
    "A03": "ADT_A03",
    "A04": "ADT_A01",
    "A05": "ADT_A05",
    "A08": "ADT_A01",
}


def segment(name: str, *fields: str) -> str:
    return FIELD.join((name, *fields))


def components(*values: str) -> str:
    return COMPONENT.join(values)


def timestamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def hl7_header(event: str) -> str:
    return segment(
        "MSH",  # the separator after the name is MSH-1
        ENCODING_CHARACTERS,  # MSH-2
        "EPIC",  # MSH-3 sending application
        "EPICADT",  # MSH-4 sending facility
        "SMS",  # MSH-5 receiving application
        "SMSADT",  # MSH-6 receiving facility
        timestamp(),  # MSH-7
        "SDUDENHOFER",  # MSH-8 security
        components("ADT", event, ADT_EVENTS[event]),  # MSH-9 message type
        str(random.randint(1, 9999999)),  # MSH-10 control ID
        "D",  # MSH-11 processing ID (debugging)
        "2.5",  # MSH-12 version
    )


def event_type(event: str) -> str:
    return segment(
        "EVN",
        event,  # EVN-1
        timestamp(),  # EVN-2 recorded
        "",  # EVN-3 planned event
        "",  # EVN-4 reason code
        "",  # EVN-5 operator ID
        timestamp(),  # EVN-6 occurred
    )


def patient_ident() -> str:
    return segment(
        "PID",
        "1",  # PID-1 set ID
        "",  # PID-2 patient ID (replaced by PID-3)
        components(str(random.randint(1, 999999999)), "", "", "EPIC", "MR"),  # PID-3 medical record number
        "",  # PID-4 alternate patient ID (replaced by PID-3)
        components(fake.last_name(), fake.first_name()),  # PID-5 name
        components(fake.last_name(), fake.first_name_female()),  # PID-6 mother's maiden name
        fake.date_of_birth(minimum_age=13, maximum_age=99).strftime("%Y%m%d"),  # PID-7
        random.choice(["M", "F", "U"]),  # PID-8 sex
        "",  # PID-9 alias
        "2054-5",  # PID-10 race (HL7 table 0005)
        components(fake.street_address(), "", fake.city(), fake.state_abbr(), fake.postcode()),  # PID-11 address
        str(random.randint(1111, 9999)),  # PID-12 county code
        fake.phone_number(),  # PID-13 home phone
        fake.phone_number(),  # PID-14 business phone
        "EN",  # PID-15 primary language
        "M",  # PID-16 marital status
        "NON",  # PID-17 religion
        f"{random.randint(1, 9999)}-{random.randint(1, 9999)}",  # PID-18 account number
    )


def patient_visit(event: str) -> str:
    return segment(
        "PV1",
        "1",  # PV1-1 set ID
        "O" if event == "A04" else "I",  # PV1-2 outpatient for registrations, otherwise inpatient
        components("", str(random.randint(100, 999))),  # PV1-3 location (room)
    )


def generate_message() -> str:
    event = random.choice(list(ADT_EVENTS))
    segments = [hl7_header(event), event_type(event), patient_ident(), patient_visit(event)]
    return "".join(line + SEGMENT_END for line in segments)
