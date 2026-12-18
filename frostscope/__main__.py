import os

from waitress import serve

from .app import create

if __name__ == "__main__":
    serve(
        create(scheduler=True),
        host=os.getenv("FROSTSCOPE_BIND", "127.0.0.1"),
        port=int(os.getenv("PORT", "8720")),
        threads=6,
        expose_tracebacks=False,
    )
