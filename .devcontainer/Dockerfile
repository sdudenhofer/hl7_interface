FROM mcr.microsoft.com/devcontainers/python:3.11

# install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh

# install ruff
RUN /usr/local/bin/uv pip install --system ruff

# Set up user

ARG USERNAME=vscode
ARG USER_UID=1000
ARG USER_GID=$USER_UID
RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_ID --gid $USER_GID -m $USERNAME
    