"""
The sniffing part: turns a video page URL into a stream record (its route: routes/resolve.py).

    sniffer/
      browser.py     the one browser of the app: one Firefox, a fresh context per sniff
      sniffer.py     one sniff: open the page, start playback, catch the stream
      resolver.py    cache in Redis, re-checks, limits concurrent sniffs
      models.py      request/response bodies, Stream
      trace.py       the timeline of one sniff
      exceptions.py  why a sniff can fail
"""
