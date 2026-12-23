"""F216: a request that ended holds neither the listener nor the callbacks of its channel.

Usage: python -I lascia_la_catena.py <NetworkObserver.js in> <NetworkObserver.js out>
Every replacement must match exactly once, or nothing is written.
"""
import sys

PAIRS = [
# 1. the copy of a body lets its tee go once it is finished
("""  finish() {
    if (!this._finished) {
""", """  finish() {
    // No chunk comes after the last: the tee, and the listener of the channel behind it, are let go with it.
    this.listener = null;
    if (!this._finished) {
"""),
# 2. a redirect: the request that follows takes the whole chain over
("""      this._originalListener = redirectedFrom._originalListener;
    }

    this._previousCallbacks = httpChannel.notificationCallbacks;
    httpChannel.notificationCallbacks = this;
""", """      this._originalListener = redirectedFrom._originalListener;
    }

    this._previousCallbacks = httpChannel.notificationCallbacks;
    if (redirectedFrom) {
      // The callbacks are inherited as the listener is: the channel of a redirect is given those of the channel it follows
      // (HttpBaseChannel::SetupReplacementChannel), which are the previous request. This one takes what is behind it.
      this._previousCallbacks = redirectedFrom._previousCallbacks;
      redirectedFrom._letGoOfTheChain();
    }
    httpChannel.notificationCallbacks = this;
"""),
# 3. what a channel says after the chain was let go goes nowhere
("""  _forwardToOriginalListener(method, ...args) {
    if (method !== 'onStopRequest')
""", """  _forwardToOriginalListener(method, ...args) {
    if (!this._originalListener)
      return;
    if (method !== 'onStopRequest')
"""),
# 4. the stop of a channel that is not the current one
("""        // request. Playwright's own Firefox reports it failed, here as the channel says.
        this._sendOnRequestFailed(aStatusCode);
      }
      return;
    }
    this._forwardToOriginalListener('onStopRequest', aRequest, aStatusCode);
    if (this._endSaid)
      return;
""", """        // request. Playwright's own Firefox reports it failed, here as the channel says.
        this._sendOnRequestFailed(aStatusCode);
      }
      if (this._endSaid && which === 'hop')
        this._letGoOfTheChain();
      return;
    }
    this._forwardToOriginalListener('onStopRequest', aRequest, aStatusCode);
    if (this._endSaid) {
      this._letGoOfTheChain();
      return;
    }
"""),
# 5. the stop of the current channel
("""      this._sendOnRequestFinished();
    } else {
      this._sendOnRequestFailed(aStatusCode);
    }
  }

  _shouldIntercept() {
""", """      this._sendOnRequestFinished();
    } else {
      this._sendOnRequestFailed(aStatusCode);
    }
    this._letGoOfTheChain();
  }

  // The last channel of this request stopped, or the request that follows it took its chain over: no channel calls it any more.
  // The engine may keep this object for long after (the callbacks of the connection the request opened stay with the
  // connection): it then holds neither the listener of the channel nor the callbacks behind it, which hold the page.
  _letGoOfTheChain() {
    this._originalListener = undefined;
    this._previousCallbacks = undefined;
  }

  _shouldIntercept() {
"""),
# 6. the stop the engine says when the listener got none
("""  _endWithItsChannel(status) {
    if (status)
      this._sendOnRequestFailed(status);
    else
      this._sendOnRequestFinished();
  }
""", """  _endWithItsChannel(status) {
    if (status)
      this._sendOnRequestFailed(status);
    else
      this._sendOnRequestFinished();
    this._letGoOfTheChain();
  }
"""),
]


def main():
    source, target = sys.argv[1:3]
    raw = open(source, "rb").read()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    for number, (old, new) in enumerate(PAIRS, 1):
        found = text.count(old)
        if found != 1:
            sys.exit("replacement %d: found %d times, nothing written" % (number, found))
        text = text.replace(old, new)
    if crlf:
        text = text.replace("\n", "\r\n")
    open(target, "wb").write(text.encode("utf-8"))
    print("written %s (%d replacements)" % (target, len(PAIRS)))


main()
