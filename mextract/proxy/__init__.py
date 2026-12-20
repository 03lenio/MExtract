"""
The relaying part: replays resolved streams to the player (its route: routes/stream.py).

    proxy/
      relay.py       one request of a stream: look up, check, fetch, rewrite or pass through
      models.py      what the relay hands back: Playlist or Passthrough
      playlist.py    HLS playlist rewriting
      exceptions.py  why a request can't be relayed, with the status the route answers
"""
