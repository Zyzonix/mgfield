#!/usr/bin/env python3
#
# file          | scripts/spool.py
# project       | mgfield
#
# Disk buffer for measurement data that could not be written to the database
# (e.g. database restart, network loss). One JSON object per line, replayed
# in order as soon as the database is reachable again.
#
import json
import os
import threading
import traceback

from scripts.logHandler import logging

_lock = threading.Lock()


# append one statement (or a batch) to the spool file, returns True if stored
def append(path, maxBytes, sql, params, many=False):
    try:
        with _lock:
            if os.path.exists(path) and os.path.getsize(path) > maxBytes:
                logging.writeError("[Spool] spool file exceeds " + str(maxBytes) + " bytes, dropping data!")
                return False
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "a") as spoolFile:
                spoolFile.write(json.dumps({"sql": sql, "params": params, "many": many}) + "\n")
        logging.write("[Spool] database not available, buffered data in " + path)
        return True
    except Exception:
        logging.writeError("[Spool] failed to write spool file " + str(path) + ", data is lost")
        logging.writeExecError(traceback.format_exc())
        return False


# replay spooled statements in a single transaction, returns number of replayed entries
def drain(path, connection, cursor):
    with _lock:
        if not os.path.isfile(path): return 0
        with open(path) as spoolFile: lines = spoolFile.readlines()

    entries = []
    for line in lines:
        if not line.strip(): continue
        try: entries.append(json.loads(line))
        except Exception: logging.writeError("[Spool] skipping corrupt line in " + path)

    try:
        for entry in entries:
            if entry["many"]: cursor.executemany(entry["sql"], [tuple(row) for row in entry["params"]])
            else: cursor.execute(entry["sql"], tuple(entry["params"]))
        connection.commit()
    except Exception:
        logging.writeError("[Spool] failed to replay buffered data, will retry later")
        logging.writeExecError(traceback.format_exc())
        try: connection.rollback()
        except Exception: pass
        return 0

    # remove replayed lines, keep anything appended in the meantime
    with _lock:
        with open(path) as spoolFile: remaining = spoolFile.readlines()[len(lines):]
        if remaining:
            with open(path, "w") as spoolFile: spoolFile.writelines(remaining)
        else:
            os.remove(path)
    logging.write("[Spool] replayed " + str(len(entries)) + " buffered entries")
    return len(entries)
