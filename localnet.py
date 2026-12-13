# -*- coding: utf-8 -*-
# =====================================================================
#  localnet.py — локальная сеть ContRolleR
#
#  Компьютеры с запущенным приложением сами находят друг друга в одной
#  Wi-Fi/локальной сети и передают напрямую, без сервера:
#    • заявки в друзья и ответы «принять / отказать / отменить»;
#    • сообщения чата;
#    • ник и SteamID для карточек.
#  Если друг не в сети — сообщение попадает в очередь и уйдёт само,
#  как только его ContRolleR появится в сети. Очередь переживает
#  перезапуск приложения. Только стандартная библиотека.
# =====================================================================

import json
import os
import socket
import threading
import time

APP_NAME = "ContRolleR"
MAGIC = b"CRR01\n"          # метка протокола
UDP_PORT = 47611            # широковещательные анонсы
TCP_PORT = 47612            # канал передачи (по умолчанию)
ANNOUNCE_INTERVAL = 3.0
ONLINE_TTL = 12.0           # сколько секунд после связи считаем «в сети»
MSG_LIMIT = 4000            # максимальный размер одного сообщения


def _data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


PEERS_FILE = os.path.join(_data_dir(), "localnet_peers.json")
QUEUE_FILE = os.path.join(_data_dir(), "localnet_queue.json")

_lock = threading.RLock()
my = {"id": "", "name": "", "steamid": ""}
peers = {}      # friend_id -> {"ip","port","name","steamid"}
online = {}     # friend_id -> время последней связи
cb = {"event": None}
started = False
solo = False    # тест на одной машине: без broadcast


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, data):
    try:
        os.makedirs(_data_dir(), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _save_peers():
    out = {fid: {"ip": p.get("ip", ""), "port": p.get("port", TCP_PORT),
                 "name": p.get("name", ""), "steamid": p.get("steamid", "")}
           for fid, p in peers.items()}
    _save_json(PEERS_FILE, out)


# --------------------------- публичное API ----------------------------

def start(my_id, name="", steamid="", on_event=None, solo_mode=False,
          tcp_port=TCP_PORT, udp_port=UDP_PORT):
    """Запускает анонсы, приёмники и очередь. Повторный вызов безопасен."""
    global started, solo
    with _lock:
        my["id"] = my_id or ""
        if name:
            my["name"] = name
        my["steamid"] = steamid or ""
        cb["event"] = on_event
        solo = solo_mode
        if started:
            return
        started = True
        for fid, p in _load_json(PEERS_FILE, {}).items():
            try:
                port = int(p.get("port", tcp_port))
            except Exception:
                port = tcp_port
            peers[fid] = {"ip": p.get("ip", ""), "port": port,
                          "name": p.get("name", ""),
                          "steamid": p.get("steamid", "")}
    threading.Thread(target=_announce_loop, args=(udp_port,),
                     daemon=True).start()
    threading.Thread(target=_udp_listen, args=(udp_port,),
                     daemon=True).start()
    threading.Thread(target=_tcp_server, args=(tcp_port,),
                     daemon=True).start()
    threading.Thread(target=_flush_loop, daemon=True).start()


def set_name(name):
    if name:
        with _lock:
            my["name"] = name


def my_name():
    with _lock:
        return my["name"] or my["id"]


def my_steamid():
    with _lock:
        return my["steamid"]


def is_online(fid):
    with _lock:
        t = online.get(fid, 0)
    return time.time() - t < ONLINE_TTL


def direct_register(fid, ip, port=TCP_PORT, name="", steamid=""):
    """Ручная регистрация соседа (для теста на одной машине)."""
    with _lock:
        peers[fid] = {"ip": ip, "port": port, "name": name,
                      "steamid": steamid}
        online[fid] = time.time()
        _save_peers()
    flush_queue(fid)


def send(kind, to, **payload):
    """Отправляет сообщение соседу; если он не в сети — в очередь.
    True — только если доставлено прямо сейчас."""
    if not to:
        return False
    msg = {"kind": kind, "to": to, "from": my["id"], "ts": time.time()}
    msg.update(payload)
    with _lock:
        p = peers.get(to)
    if p and _tcp_deliver(p["ip"], p.get("port", TCP_PORT), msg):
        with _lock:
            online[to] = time.time()
        return True
    queue_for(to, msg)
    return False


def queue_for(to, msg):
    with _lock:
        q = _load_json(QUEUE_FILE, [])
        if len(q) > 500:
            q = q[-500:]
        q.append({"to": to, "msg": msg})
        _save_json(QUEUE_FILE, q)


def flush_queue(fid=None):
    """Пытается доставить накопленное (всем или одному соседу)."""
    with _lock:
        q = _load_json(QUEUE_FILE, [])
        if not q:
            return []
        rest, done = [], []
        for it in q:
            to = it.get("to") or ""
            if fid and to != fid:
                rest.append(it)
                continue
            p = peers.get(to)
            if p and _tcp_deliver(p["ip"], p.get("port", TCP_PORT),
                                  it["msg"]):
                done.append(to)
            else:
                rest.append(it)
        if len(rest) != len(q):
            _save_json(QUEUE_FILE, rest)
        return done


# ------------------------------ сеть ----------------------------------

def _tcp_deliver(ip, port, msg):
    if not ip:
        return False
    try:
        data = (MAGIC + json.dumps(msg, ensure_ascii=False)
                .encode("utf-8") + b"\n")
        if len(data) > MSG_LIMIT:
            return False
        s = socket.create_connection((ip, port), timeout=3)
        s.sendall(data)
        s.settimeout(3)
        ack = s.recv(8)
        s.close()
        return ack.startswith(b"OK")
    except Exception:
        return False


def _tcp_server(port):
    try:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("", port))
        srv.listen(8)
    except Exception as ex:
        print("localnet: порт", port, "занят —", ex)
        return
    while True:
        try:
            conn, addr = srv.accept()
        except Exception:
            time.sleep(0.2)
            continue
        threading.Thread(target=_tcp_serve, args=(conn, addr),
                         daemon=True).start()


def _tcp_serve(conn, addr):
    try:
        conn.settimeout(4)
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf += chunk
            if len(buf) > 1024 * 1024:
                break
        if not buf.startswith(MAGIC):
            return
        msg = json.loads(buf[len(MAGIC):].strip().decode("utf-8"))
        _handle(msg, addr)
        conn.sendall(b"OK\n")
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _handle(msg, addr):
    fid = msg.get("from") or ""
    if not fid:
        return
    to = msg.get("to") or ""
    if to and my["id"] and to != my["id"]:
        return
    with _lock:
        old = peers.get(fid) or {}
        peers[fid] = {"ip": addr[0], "port": old.get("port", TCP_PORT),
                      "name": msg.get("name") or old.get("name", ""),
                      "steamid": msg.get("steamid")
                      or old.get("steamid", "")}
        online[fid] = time.time()
        _save_peers()
    _fire(msg.get("kind") or "info",
          {"from": fid, "text": msg.get("text", ""),
           "name": msg.get("name", ""), "steamid": msg.get("steamid", "")})


def _announce_loop(udp_port=UDP_PORT):
    while True:
        if not solo:
            _announce_once(udp_port)
        time.sleep(ANNOUNCE_INTERVAL)


def _announce_once(udp_port=UDP_PORT):
    if not my["id"]:
        return
    pkt = (MAGIC + json.dumps({"id": my["id"], "name": my["name"],
                               "steamid": my["steamid"], "port": TCP_PORT},
                              ensure_ascii=False).encode("utf-8") + b"\n")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(pkt, ("255.255.255.255", udp_port))
    except Exception:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass


def _udp_listen(udp_port=UDP_PORT):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", udp_port))
    except Exception as ex:
        print("localnet: UDP-приёмник не стартовал —", ex)
        return
    while True:
        try:
            data, addr = s.recvfrom(65536)
        except Exception:
            time.sleep(0.2)
            continue
        if not data.startswith(MAGIC):
            continue
        try:
            info = json.loads(data[len(MAGIC):].strip().decode("utf-8"))
        except Exception:
            continue
        fid = info.get("id") or ""
        if not fid or fid == my["id"]:
            continue
        with _lock:
            old = peers.get(fid) or {}
            try:
                port = int(info.get("port", TCP_PORT))
            except Exception:
                port = TCP_PORT
            peers[fid] = {"ip": addr[0], "port": port,
                          "name": info.get("name") or old.get("name", ""),
                          "steamid": info.get("steamid")
                          or old.get("steamid", "")}
            online[fid] = time.time()
            _save_peers()
        try:
            flush_queue(fid)
        except Exception:
            pass


def _flush_loop():
    while True:
        time.sleep(5)
        try:
            flush_queue()
        except Exception:
            pass


def _fire(kind, data):
    f = cb["event"]
    if not f:
        return
    try:
        f(kind, data)
    except Exception as ex:
        print("localnet: обработчик события:", ex)
