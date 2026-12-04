"""ShortListAI v2 backend."""

import asyncio
import sys

if sys.platform == "win32":
    # psycopg's async mode can't run on Windows' default (Proactor) event loop. Servers run on
    # Linux; this only lets the API and workers start on a Windows development machine.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
