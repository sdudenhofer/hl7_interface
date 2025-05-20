from setuptools import find_packages, setup

setup(
    name="hl7pipeline",
    packages=find_packages(exclude=["hl7pipeline_tests"]),
    install_requires=[
        "dagster",
        "dagster-cloud"
    ],
    extras_require={"dev": ["dagster-webserver", "pytest"]},
)
