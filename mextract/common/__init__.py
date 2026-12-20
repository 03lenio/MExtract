"""
Code both parts of the app (sniffer and proxy) use:

    settings.py    configuration from environment variables
    services.py    shared objects: settings, guard, Redis client, HTTP client to the CDNs
    redis/         the stream record format and the Redis client
    links.py       the format of proxy links
    guard.py       the SSRF guard; exceptions.py its exception
    config.py      helpers for reading environment variables
"""
