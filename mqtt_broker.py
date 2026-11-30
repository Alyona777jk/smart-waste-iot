import socket, threading

clients = []
lock = threading.Lock()

def handle_client(conn):
    with lock:
        clients.append(conn)
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                break
            ptype = data[0] & 0xF0
            if ptype == 0x10:  # CONNECT -> CONNACK
                conn.sendall(b'\x20\x02\x00\x00')
            elif ptype == 0x80:  # SUBSCRIBE -> SUBACK
                msg_id = data[2:4]
                conn.sendall(b'\x90\x03' + msg_id + b'\x00')
            elif ptype == 0xC0:  # PINGREQ -> PINGRESP
                conn.sendall(b'\xd0\x00')
            elif ptype == 0x30:  # PUBLISH -> пересилаємо всім підписникам
                with lock:
                    for c in list(clients):
                        if c != conn:
                            try:
                                c.sendall(data)
                            except Exception:
                                pass
    except Exception:
        pass
    finally:
        with lock:
            if conn in clients:
                clients.remove(conn)
        conn.close()

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(('0.0.0.0', 1883))
server.listen(50)
print("Local MQTT Broker running on port 1883...")
while True:
    conn, _ = server.accept()
    threading.Thread(target=handle_client, args=(conn,), daemon=True).start()
