"""Faster answers when many people use the app at the same time.

After every click Streamlit lets Python look through all objects in memory for rubbish. Most of ours never change (libraries, translations,
country data: about 950,000 objects), and looking at them again took 0.2 to 0.5 seconds for every click, while everybody else waited.
settle() puts what is there aside a few times in the life of the server: soon after the start, and later, when more pages were opened.
Objects set aside are still freed in the normal way; only rubbish that points at itself would stay, so this is done three times, not always.
"""
from __future__ import annotations

import gc
import itertools

AT = (4, 40, 400)                                           # page views since the server started
_views = itertools.count(1)


def settle() -> bool:
    if next(_views) not in AT:
        return False
    gc.collect()
    gc.freeze()
    return True
