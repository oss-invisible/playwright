"""Probe, never merged (F382): the traces put in NetworkObserver.js, and the fix under test."""


def after(anchor, code):
    return (anchor, anchor + code)


TRACE = [
    after("    this._followed = redirectedFrom;\n",
          "    traceNetwork('probe', 'new', {requestId: this.requestId, url: httpChannel.URI.spec, frameId: this._frameId,"
          " page: !!this._pageNetwork});\n"),
    after("    const interceptController = this._fallThroughInterceptController();\n",
          "    traceNetwork('probe', 'shouldPrepare', {requestId: this.requestId, url: aURI && aURI.spec,"
          " same: channel === this.httpChannel, serviceWorker: !!interceptController});\n"),
    after("  channelIntercepted(intercepted) {\n",
          "    traceNetwork('probe', 'intercepted', {requestId: this.requestId,"
          " yields: this._shouldYieldInterceptionToServiceWorker, sent: this._sentOnRequest});\n"),
    after("  onStartRequest(aRequest) {\n    const which = this._whichChannel(aRequest);\n",
          "    traceNetwork('probe', 'start', {requestId: this.requestId, which, sent: this._sentOnRequest});\n"),
    after("  _onInternalRedirect(newChannel) {\n",
          "    traceNetwork('probe', 'internalRedirect', {requestId: this.requestId, to: newChannel.channelId + ''});\n"),
    after("  _onInternalRedirectReady() {\n",
          "    traceNetwork('probe', 'internalRedirectReady', {requestId: this.requestId});\n"),
    after("    const channelId = httpChannel.channelId + '';\n    const redirectedFrom = this._expectedRedirect.get(channelId);\n",
          "    traceNetwork('probe', 'modifyRequest', {channelId, url: httpChannel.URI.spec,"
          " expected: !!redirectedFrom, known: this._channelToRequest.has(httpChannel),"
          " type: loadInfo.internalContentPolicyType});\n"),
    after("  _sendOnRequest(isIntercepted) {\n",
          "    traceNetwork('probe', 'sendOnRequest', {requestId: this.requestId, url: this.httpChannel && this.httpChannel.URI.spec,"
          " sent: this._sentOnRequest, ended: this._endSaid, page: !!this._pageNetwork});\n"),
]

FIX = []
