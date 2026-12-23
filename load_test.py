"""How many people can use the app at the same time? Real browser connections, without a browser, to the app on THIS computer.

Start the app first, then:  python load_test.py http://localhost:8601 5 15 30
Every number is one round: so many visitors open a page and then open three more, with a pause of 2 to 5 seconds, as people do.
Only an address of this computer is accepted: a load test against an online server disturbs its users and may break the rules of the host.
"""
from __future__ import annotations

import asyncio
import random
import sys
import time
import urllib.parse

from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from tornado.httpclient import HTTPRequest
from tornado.websocket import websocket_connect

PAGES = ("", "plan", "boq", "water", "prices", "countries", "power", "risk", "org", "programme")
LIMIT = 60                                                  # seconds; slower counts as failed


async def _page(ws, page: str) -> float:
    m = BackMsg()
    m.rerun_script.query_string = f"for={page}" if page else ""
    start = time.perf_counter()
    await ws.write_message(m.SerializeToString(), binary=True)
    while True:
        got = await asyncio.wait_for(ws.read_message(), LIMIT)
        if got is None:
            raise ConnectionError("closed")
        f = ForwardMsg.FromString(got)
        if f.WhichOneof("type") == "script_finished" and f.script_finished == ForwardMsg.FINISHED_SUCCESSFULLY:
            return time.perf_counter() - start


async def _visitor(address: str, n: int) -> list[float | None]:
    pick, out = random.Random(n), []
    await asyncio.sleep(pick.uniform(0, 3))
    try:
        ws = await websocket_connect(HTTPRequest(address, headers={"Sec-WebSocket-Protocol": "streamlit"}), max_message_size=200_000_000)
        for _ in range(4):
            out.append(await _page(ws, pick.choice(PAGES)))
            await asyncio.sleep(pick.uniform(2, 5))
        ws.close()
    except Exception as e:
        print("  visitor", n, type(e).__name__, str(e)[:80])
        out.append(None)
    return out


async def main(url: str, rounds: list[int]) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.hostname not in ("localhost", "127.0.0.1", "::1"):
        sys.exit("Only an address of this computer, for example http://localhost:8601")
    address = f"ws://{parts.netloc}/_stcore/stream"
    print("visitors  pages  failed  middle s  slow 5 % s  slowest s")
    for n in rounds:
        times = [t for x in await asyncio.gather(*(_visitor(address, i) for i in range(n))) for t in x]
        good = sorted(t for t in times if t is not None)
        if not good:
            print(f"{n:8d}      0  {len(times):6d}")
            continue
        print(f"{n:8d}  {len(good):5d}  {len(times) - len(good):6d}  {good[len(good) // 2]:8.1f}  {good[min(len(good) - 1, int(len(good) * .95))]:10.1f}  {good[-1]:9.1f}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], [int(x) for x in sys.argv[2:]]))
