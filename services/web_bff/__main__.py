"""Run the Web BFF with ``python -m services.web_bff``."""

from __future__ import annotations

import uvicorn

from .settings import WebSettings


def main() -> None:
    settings = WebSettings.from_env()
    uvicorn.run(
        "services.web_bff.app:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
