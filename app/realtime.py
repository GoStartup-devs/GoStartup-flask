"""Real-time updates: PostgreSQL LISTEN/NOTIFY -> Server-Sent Events.

The triggers trg_realtime_<table> (database/team_11_triggers_and_functions.sql,
section 5) send a message such as {"table": "project", "op": "UPDATE"} on the
channel 'gostartup_changes' whenever a GoStartup table changes, whoever changes
it: this app, psql, pgAdmin, or a teammate on a shared server.

One background thread per server process keeps ONE extra connection open with
LISTEN gostartup_changes and hands every message to the open pages: each page
holds a stream on /api/events (app/routes/api.py), which reads from its own
queue here. static/js/live.js then refreshes the page when a table it shows
has changed.
"""
import queue
import threading
import time

import psycopg

CHANNEL = "gostartup_changes"
HEARTBEAT_SECONDS = 15       # a comment line keeps idle streams open and notices closed tabs
QUEUE_SIZE = 200             # a page that stops reading loses old messages, not the server


class ChangeHub:
    """Fan-out of database change messages to every open /api/events stream."""

    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers = set()
        self._thread = None
        self._ready = threading.Event()

    def start(self, conninfo, wait=5.0):
        """Start the LISTEN thread once (on the first stream) and wait until it listens,
        so that a change made right after the page opened is not missed."""
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._ready.clear()
                self._thread = threading.Thread(target=self._listen, args=(conninfo,),
                                                name="gostartup-listen", daemon=True)
                self._thread.start()
        self._ready.wait(wait)
        return self._ready.is_set()

    @property
    def listening(self):
        return self._ready.is_set()

    def subscribe(self):
        stream = queue.Queue(maxsize=QUEUE_SIZE)
        with self._lock:
            self._subscribers.add(stream)
        return stream

    def unsubscribe(self, stream):
        with self._lock:
            self._subscribers.discard(stream)

    def publish(self, payload):
        with self._lock:
            subscribers = list(self._subscribers)
        for stream in subscribers:
            try:
                stream.put_nowait(payload)
            except queue.Full:
                pass

    def _listen(self, conninfo):
        delay = 1
        while True:
            try:
                with psycopg.connect(conninfo, autocommit=True) as conn:
                    conn.execute("LISTEN " + CHANNEL)
                    self._ready.set()
                    delay = 1
                    for note in conn.notifies():
                        self.publish(note.payload)
            except psycopg.Error:
                # Server restarted or unreachable: try again, waiting longer each time
                self._ready.clear()
                time.sleep(delay)
                delay = min(delay * 2, 30)


hub = ChangeHub()


def event_stream(stream):
    """Text of the Server-Sent Events response for one page."""
    try:
        yield "retry: 3000\n\n"               # the browser reconnects after 3 s if cut off
        while True:
            try:
                payload = stream.get(timeout=HEARTBEAT_SECONDS)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            yield "event: change\ndata: %s\n\n" % payload
    finally:
        hub.unsubscribe(stream)
