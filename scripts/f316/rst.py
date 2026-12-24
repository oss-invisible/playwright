import socket,struct,sys,threading,collections,platform
L=socket.socket(); L.bind(("127.0.0.1",0)); L.listen(128); port=L.getsockname()[1]
def acc():
    while True:
        try: c,_=L.accept()
        except OSError: return
        c.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack("HH" if sys.platform=="win32" else "ii",1,0)); c.close()
threading.Thread(target=acc,daemon=True).start()
r=collections.Counter()
for i in range(20000):
    try: socket.create_connection(("127.0.0.1",port),timeout=5).close(); r["ok"]+=1
    except OSError as e: r[type(e).__name__]+=1
print(platform.system(), dict(r)); L.close()
