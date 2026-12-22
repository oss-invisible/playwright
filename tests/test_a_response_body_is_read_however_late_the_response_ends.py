"""`response.body()` waits for the end of the response with no time limit, as Playwright's does: a response that streams for longer than a few
seconds was read before its end and failed with the engine's "request not found"."""
from invisible_playwright._juggler.server import ResponseDispatcher

ENDS_AFTER_S = 30.0


class _Page:
    def __init__(self, request):
        self.request = request

    def send(self, method, params):
        if not self.request.ended:
            raise RuntimeError('Request "17" is not found')
        return {"base64body": "bGF0ZQ=="}


class _Request:
    """A request whose response ends `ENDS_AFTER_S` seconds from now, on a clock that only the wait moves."""

    request_id = "17"

    def __init__(self):
        self.ended = False
        self.page = _Page(self)

    def wait_end(self, timeout=None):
        if timeout is None or timeout >= ENDS_AFTER_S:
            self.ended = True


def test_the_body_of_a_response_that_ends_late_is_read():
    response = ResponseDispatcher.__new__(ResponseDispatcher)
    response.request = _Request()
    assert response.op_body({}) == {"binary": "bGF0ZQ=="}
