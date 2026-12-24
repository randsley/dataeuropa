import pytest


def skip_if_host_down(url):
    """A publisher's server that cannot be reached says nothing about this package.

    One plain request, without the client's retries. An open port is not enough: a server can
    accept the connection and then stall. An HTTP error status is an answer, and does not skip.
    """
    import requests

    try:
        requests.head(url, allow_redirects=True, timeout=(15, 30))
    except (requests.ConnectionError, requests.Timeout) as e:
        pytest.skip(f"publisher's server unreachable: {e}")
