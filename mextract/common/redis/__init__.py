"""
Everything Redis, shared by the api and the proxy:

    store.py     the record format, the key names and the proxy link format
    client.py    the Redis client, reading and writing records (its one instance: common/services.py)
"""
