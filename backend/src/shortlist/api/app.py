"""FastAPI application (docs/API.md). Routes arrive with M1-T10; base path is `/v1`."""

from fastapi import FastAPI

API_VERSION = "2.0.0.dev0"


def create_app() -> FastAPI:
    return FastAPI(title="ShortListAI API", version=API_VERSION)


app = create_app()
