#!/bin/bash
uv init
uv add pandas random faker
uv sync
ruff check --fix .
ruff format .