import random
import datetime
from faker import Faker
import string

Faker.seed()
fake = Faker()

seperator = '||'

def generate_address() -> str:
    # Generating random addresses for random HL7 data
    old_add = fake.address()
    new_add = old_add.replace(' ', '^')
    add1 = new_add.replace('\\n', '^')
    address = add1.replace(',', '')
    return address

def hl7_header():
    datetimestamp = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    header = 'MSH'
    encoding = '^~|&'
    sending_app = 'EPIC'
    sending_fac = 'EPICADT'
    receiving_app = 'SMS'
    receiving_fac = 'SMSADT'
    generate_sec = str(fake.last_name())
    generate_first = str(random.choice(string.ascii_lowercase))
    security = generate_sec + generate_first
    datetimestamp = str(fake.past_datetime)
    security = 'SDUDENHOFER'
    message_type = 'ADT^A04'
    message_control_id = str(random.randint(0000000, 9999999))
    processing_id = 'D'
    version_id = '2.5'
    header_data = header + seperator + encoding + seperator + sending_app + seperator + sending_fac \
        + seperator + receiving_app + seperator + receiving_fac + seperator +\
    datetimestamp +  seperator + security + seperator + message_type + seperator + message_control_id +\
        seperator + processing_id + seperator + version_id
    return header_data

def event_type():
    event_type_code = 'EVN||'
    recorded_datetime = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    planned_event = '||||'
    event_reason_code = '||'
    operator_id = '||'
    event_datetime = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    event_data = event_type_code + recorded_datetime + planned_event + \
    event_reason_code + operator_id + event_datetime
    return event_data

def patient_ident(address):
    sex = ['M', 'F', 'N']
    set_id = 'PID||'
    patient_id = str(random.randint(0, 999999999)) + "||"
    patient_id_list = 'D 1||'
    alt_patient_id = str(random.randint(0, 999999999)) + "||"
    name = str(fake.name())
    patient_name = name.split(' ')[1].strip(" ") + " " + name.split(' ')[0].strip(" ") + "^^^^||"
    new_pn = patient_name.replace(' ', '^')
    # patient_name = patient_name.join('^^^^||')
    maiden_name = str(fake.name_female())
    mother_maiden = maiden_name.split(' ')[1].strip(" ") + " " + maiden_name.split(' ')[0].strip(" ") + "^^^^||"
    mother_maiden_name = mother_maiden.replace(' ', '^')
    dob = fake.date_of_birth(minimum_age=13, maximum_age=99).strftime('%Y%m%d') + "||"
    patient_sex = str(random.choice(sex)) + "||"
    alias = "||"
    race = 'B||'
    patient_address = address
    county_code = str(random.randint(1111, 9999)) + "||"
    home_phone = str(fake.phone_number()) + "||"
    bus_phone = str(fake.phone_number()) + "||"
    prim_lang = 'EN^^||'
    marital_status = 'M||'
    religion = 'NON||'
    account_number = str(random.randint(1, 9999)) + "-" + str(random.randint(1, 9999)) + "||"
    identification = set_id + patient_id + patient_id_list + alt_patient_id + \
    new_pn + mother_maiden_name + dob + patient_sex + alias + race + \
    patient_address + county_code + home_phone + bus_phone + prim_lang + \
    marital_status + religion + account_number
    return identification



if __name__ == "__main__":
    number = random.randint(1, 999)
    output = open('data/hl7-testdata-' + str(number) + '.txt', 'w+')
    count = 0
    while count <= number:
        add = generate_address()
        header = hl7_header()
        event = event_type()
        patient = patient_ident(add)
        output.write(header)
        output.write("\n")
        output.write(event)
        output.write("\n")
        output.write(patient)
        output.write("\n\n")
        count += 1

