"""Entry point for pluginlake FastAPI service (`python -m pluginlake`)."""

import uvicorn

from pluginlake.api.app import create_app
from pluginlake.api.config import ServerSettings

app = create_app()


def main() -> None:
    """Start the API at the configured address."""
    server = ServerSettings.load()
    uvicorn.run(app, host=server.host, port=server.port)


if __name__ == "__main__":
    main()
