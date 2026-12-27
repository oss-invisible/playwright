"""Probe (branch only): the two changes of Juggler's JavaScript whose cost the run compares. Every ``old`` text is found exactly once, after the replacements before it.

``A`` makes the same events cheaper. ``B`` (on top of ``A``) keeps on the path of a request only what changes it: the values that can differ later are read when the event happens, the event is
built and written when the main thread is idle, or before any other message to the client, so the order the client sees stays the order the events were emitted in. A request held by a route
goes out at once, after whatever waits before it.
"""

A_OBSERVER = [
    (
        "function causeTypeToString(causeType) {\n"
        "  for (let key in Ci.nsIContentPolicy) {\n"
        "    if (Ci.nsIContentPolicy[key] === causeType)\n"
        "      return key;\n"
        "  }\n"
        "  return 'TYPE_OTHER';\n"
        "}\n",
        "let causeTypeNames = null;\n"
        "function causeTypeToString(causeType) {\n"
        "  if (!causeTypeNames) {\n"
        "    causeTypeNames = new Map();\n"
        "    for (let key in Ci.nsIContentPolicy) {\n"
        "      if (!causeTypeNames.has(Ci.nsIContentPolicy[key]))\n"
        "        causeTypeNames.set(Ci.nsIContentPolicy[key], key);\n"
        "    }\n"
        "  }\n"
        "  return causeTypeNames.get(causeType) || 'TYPE_OTHER';\n"
        "}\n",
    ),
    (
        "      if (!this._pageNetwork && !this._aWindowWouldBeOffered())\n"
        "        throw Cr.NS_ERROR_NO_INTERFACE;\n"
        "      return this;\n",
        "      if (!this._pageNetwork && !this._aWindowWouldBeOffered())\n"
        "        return null;\n"
        "      return this;\n",
    ),
    (
        "    if (iid.equals(Ci.nsIAuthPrompt))  // Block nsIAuthPrompt - we want nsIAuthPrompt2 to be used instead.\n"
        "      throw Cr.NS_ERROR_NO_INTERFACE;\n"
        "    if (this._previousCallbacks)\n"
        "      return this._previousCallbacks.getInterface(iid);\n"
        "    throw Cr.NS_ERROR_NO_INTERFACE;\n",
        "    if (iid.equals(Ci.nsIAuthPrompt))  // Block nsIAuthPrompt - we want nsIAuthPrompt2 to be used instead.\n"
        "      return null;\n"
        "    if (this._previousCallbacks)\n"
        "      return this._previousCallbacks.getInterface(iid);\n"
        "    return null;\n",
    ),
    (
        "  const asReceived = new Set();\n"
        "  for (const {name, value} of inForce) {\n"
        "    const lower = name.toLowerCase();\n"
        "    const lines = received.filter(line => line.name.toLowerCase() === lower).map(line => line.value);\n",
        "  const asReceived = new Set();\n"
        "  const byName = new Map();\n"
        "  for (const line of received) {\n"
        "    const key = line.name.toLowerCase();\n"
        "    const list = byName.get(key);\n"
        "    if (list)\n"
        "      list.push(line.value);\n"
        "    else\n"
        "      byName.set(key, [line.value]);\n"
        "  }\n"
        "  for (const {name, value} of inForce) {\n"
        "    const lower = name.toLowerCase();\n"
        "    const lines = byName.get(lower) || [];\n",
    ),
]

A_DISPATCHER = [
    (
        "    if (!checkScheme(scheme, params || {}, details))\n",
        "    if (domain !== 'Network' && !checkScheme(scheme, params || {}, details))\n",
    ),
]

B_OBSERVER = [
    (
        "    pageNetwork.emit(PageNetwork.Events.Request, {\n"
        "      url: this.httpChannel.URI.spec,\n"
        "      frameId: this._frameId,\n"
        "      isIntercepted,\n"
        "      requestId: this.requestId,\n"
        "      redirectedFrom: this.redirectedFromId,\n",
        "    // Read now: the channel changes after this (the cache adds its validators, an authentication its header), or goes away.\n"
        "    const url = this.httpChannel.URI.spec;\n"
        "    const postData = readRequestPostData(this.httpChannel);\n"
        "    const headers = requestHeaders(this.httpChannel);\n"
        "    const method = this.httpChannel.requestMethod;\n"
        "    const frameId = this._frameId, requestId = this.requestId, redirectedFrom = this.redirectedFromId, navigationId = this.navigationId;\n"
        "    pageNetwork.emit(PageNetwork.Events.Request, {url, frameId, isIntercepted, requestId, navigationId, __build: () => ({\n"
        "      url,\n"
        "      frameId,\n"
        "      isIntercepted,\n"
        "      requestId,\n"
        "      redirectedFrom,\n",
    ),
    (
        "      postData: readRequestPostData(this.httpChannel),\n"
        "      headers: requestHeaders(this.httpChannel),\n"
        "      method: this.httpChannel.requestMethod,\n"
        "      navigationId: this.navigationId,\n"
        "      cause: causeTypeToString(causeType),\n"
        "      internalCause: causeTypeToString(internalCauseType),\n"
        "    }, this._frameId);\n",
        "      postData,\n"
        "      headers,\n"
        "      method,\n"
        "      navigationId,\n"
        "      cause: causeTypeToString(causeType),\n"
        "      internalCause: causeTypeToString(internalCauseType),\n"
        "    })}, this._frameId);\n",
    ),
    (
        "    const { status, statusText, headers } = responseHead(this.httpChannel, opt_statusCode, opt_statusText);\n",
        "    const { status, statusText, rows } = responseHeadRows(this.httpChannel, opt_statusCode, opt_statusText);\n",
    ),
    (
        "    pageNetwork.emit(PageNetwork.Events.Response, {\n"
        "      requestId: this.requestId,\n",
        "    // Read now what belongs to this channel at this moment; the certificate fields and the joining of the header rows come later.\n"
        "    const requestId = this.requestId, fromServiceWorker = this._fulfilledByServiceWorker;\n"
        "    const securityInfo = this.httpChannel.securityInfo;\n"
        "    pageNetwork.emit(PageNetwork.Events.Response, {requestId, __build: () => ({\n"
        "      requestId,\n",
    ),
    (
        "      securityDetails: getSecurityDetails(this.httpChannel),\n"
        "      fromCache,\n"
        "      headers,\n",
        "      securityDetails: getSecurityDetails({securityInfo}),\n"
        "      fromCache,\n"
        "      headers: rows ? mergedHeaders(rows) : [],\n",
    ),
    (
        "      fromServiceWorker: this._fulfilledByServiceWorker,\n"
        "    }, this._frameId);\n",
        "      fromServiceWorker,\n"
        "    })}, this._frameId);\n",
    ),
    (
        "function receivedHeaders(httpChannel) {\n"
        "  const collect = rows => ({visitHeader: (name, value) => rows.push({name, value})});\n"
        "  const inForce = [];\n"
        "  httpChannel.visitResponseHeaders(collect(inForce));\n"
        "  const received = [];\n"
        "  httpChannel.visitOriginalResponseHeaders(collect(received));\n",
        "function receivedHeaders(httpChannel) {\n"
        "  return mergedHeaders(visitedHeaders(httpChannel));\n"
        "}\n"
        "\n"
        "function visitedHeaders(httpChannel) {\n"
        "  const collect = rows => ({visitHeader: (name, value) => rows.push({name, value})});\n"
        "  const inForce = [];\n"
        "  httpChannel.visitResponseHeaders(collect(inForce));\n"
        "  const received = [];\n"
        "  httpChannel.visitOriginalResponseHeaders(collect(received));\n"
        "  return {inForce, received};\n"
        "}\n"
        "\n"
        "function responseHeadRows(httpChannel, opt_statusCode, opt_statusText) {\n"
        "  let rows = null;\n"
        "  let status = opt_statusCode || 0;\n"
        "  let statusText = opt_statusText || '';\n"
        "  try {\n"
        "    status = httpChannel.responseStatus;\n"
        "    statusText = httpChannel.responseStatusText;\n"
        "    rows = visitedHeaders(httpChannel);\n"
        "  } catch (e) {\n"
        "    // Response headers, status and/or statusText are not available\n"
        "    // when redirect did not actually hit the network.\n"
        "  }\n"
        "  return {status, statusText, rows};\n"
        "}\n"
        "\n"
        "function mergedHeaders({inForce, received}) {\n",
    ),
]

B_DISPATCHER = [
    (
        "    this._rootSession = new ProtocolSession(this, undefined);\n",
        "    this._rootSession = new ProtocolSession(this, undefined);\n"
        "    this._pending = [];\n"
        "    this._idleAsked = false;\n",
    ),
    (
        "    this._rootSession = null;\n"
        "    this._sessions.clear();\n",
        "    this._rootSession = null;\n"
        "    this._sessions.clear();\n"
        "    this._pending = [];\n",
    ),
    (
        "      this._connection.send(JSON.stringify({id, sessionId, result}));\n",
        "      this._drain();\n"
        "      this._connection.send(JSON.stringify({id, sessionId, result}));\n",
    ),
    (
        "      this._connection.send(JSON.stringify({id, sessionId, error: {\n",
        "      this._drain();\n"
        "      this._connection.send(JSON.stringify({id, sessionId, error: {\n",
    ),
    (
        "  _emitEvent(sessionId, eventName, params) {\n",
        "  _emitEvent(sessionId, eventName, params) {\n"
        "    // What only tells the client about the network waits for an idle main thread; a request held by a route, and everything else, goes out now, behind what waits.\n"
        "    if (eventName.startsWith('Network.') && !(eventName === 'Network.requestWillBeSent' && params.isIntercepted)) {\n"
        "      this._pending.push([sessionId, eventName, params]);\n"
        "      if (!this._idleAsked) {\n"
        "        this._idleAsked = true;\n"
        "        ChromeUtils.idleDispatch(() => {\n"
        "          this._idleAsked = false;\n"
        "          this._drain();\n"
        "        }, {timeout: 50});\n"
        "      }\n"
        "      return;\n"
        "    }\n"
        "    this._drain();\n"
        "    this._send(sessionId, eventName, params);\n"
        "  }\n"
        "\n"
        "  _drain() {\n"
        "    const pending = this._pending;\n"
        "    if (!pending.length)\n"
        "      return;\n"
        "    this._pending = [];\n"
        "    for (const [sessionId, eventName, params] of pending) {\n"
        "      try {\n"
        "        this._send(sessionId, eventName, params);\n"
        "      } catch (e) {\n"
        "        dump(`\\n ERROR: ${e.message} ${e.stack}\\n`);\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "\n"
        "  _send(sessionId, eventName, params) {\n"
        "    if (params && params.__build)\n"
        "      params = params.__build();\n",
    ),
]

# Step 0 of the design of a native tap: A+B with the heavy reads of the channel replaced by fixed values (header rows, security info, times, address, sizes).
# The address of the request, its id and its method stay real: the client uses them. What is left is the most such a tap could leave on the path of a request.
FIXED_READS = [
    (
        "    const headers = requestHeaders(this.httpChannel);\n    const method = this.httpChannel.requestMethod;\n",
        "    const headers = [{name: 'x-fixed', value: '1'}];\n    const method = this.httpChannel.requestMethod;\n",
    ),
    ("    const securityInfo = this.httpChannel.securityInfo;\n", "    const securityInfo = null;\n"),
    ("    rows = visitedHeaders(httpChannel);\n", "    rows = null;\n"),
    (
        "    this.httpChannel.QueryInterface(Ci.nsIHttpChannelInternal);\n"
        "    this.httpChannel.QueryInterface(Ci.nsITimedChannel);\n"
        "    const timing = {\n"
        "      startTime: this.httpChannel.channelCreationTime,\n"
        "      domainLookupStart: this.httpChannel.domainLookupStartTime,\n"
        "      domainLookupEnd: this.httpChannel.domainLookupEndTime,\n"
        "      connectStart: this.httpChannel.connectStartTime,\n"
        "      secureConnectionStart: this.httpChannel.secureConnectionStartTime,\n"
        "      connectEnd: this.httpChannel.connectEndTime,\n"
        "      requestStart: this.httpChannel.requestStartTime,\n"
        "      responseStart: this.httpChannel.responseStartTime,\n"
        "    };\n",
        "    const timing = {startTime: 0, domainLookupStart: 0, domainLookupEnd: 0, connectStart: 0, secureConnectionStart: 0, connectEnd: 0, requestStart: 0, responseStart: 0};\n",
    ),
    (
        "    try {\n"
        "      remoteIPAddress = this.httpChannel.remoteAddress;\n"
        "      remotePort = this.httpChannel.remotePort;\n"
        "    } catch (e) {\n"
        "      // remoteAddress is not defined for cached requests.\n"
        "    }\n",
        "    remoteIPAddress = '127.0.0.1';\n    remotePort = 80;\n",
    ),
    ("      let responseEndTime = this.httpChannel.responseEndTime;\n", "      let responseEndTime = 0;\n"),
    ("        protocolVersion = this.httpChannel.protocolVersion;\n", "        protocolVersion = 'http/1.1';\n"),
    (
        "        transferSize: this.httpChannel.transferSize,\n        encodedBodySize: this.httpChannel.encodedBodySize,\n",
        "        transferSize: 0,\n        encodedBodySize: 0,\n",
    ),
]
