#!/usr/bin/env python3
#
# file          | scripts/retention.py
# project       | mgfield
#
# Keeps the database from growing without limit:
#  - raw measurements older than rawDataDays are condensed to one row per minute
#    (average/min/max) in `mgfield_minute` and then deleted from `mgfield`.
#    The minute table is kept forever, so no long-term information is lost.
#  - sysstats/netstats/temperature rows older than statsDays are deleted.
#
import traceback
from datetime import datetime, timedelta, timezone

from scripts.logHandler import logging

# table names are fixed constants, never user input
STATS_TABLES = ("sysstats", "netstats", "temperature")
DELETE_CHUNK = 10000

AXES = ("x", "y", "z", "out")

AGGREGATE_SQL = (
    "INSERT INTO `mgfield_minute` (`time_utc`, `sample_count`, "
    + ", ".join("`%s_avg`, `%s_min`, `%s_max`" % (a, a, a) for a in AXES) + ") "
    "SELECT DATE_FORMAT(`time_utc`, '%%Y-%%m-%%d %%H:%%i:00'), COUNT(*), "
    + ", ".join("AVG(`%s_value`), MIN(`%s_value`), MAX(`%s_value`)" % (a, a, a) for a in AXES) + " "
    "FROM `mgfield` WHERE `time_utc` >= %s AND `time_utc` < %s "
    "GROUP BY DATE_FORMAT(`time_utc`, '%%Y-%%m-%%d %%H:%%i:00') "
    "ON DUPLICATE KEY UPDATE `sample_count` = VALUES(`sample_count`), "
    + ", ".join("`%s_avg` = VALUES(`%s_avg`), `%s_min` = VALUES(`%s_min`), `%s_max` = VALUES(`%s_max`)" % (a, a, a, a, a, a) for a in AXES)
)


def _cutoff(days):
    # cut at a full minute so no minute is ever aggregated incompletely
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(second=0, microsecond=0, tzinfo=None)


# condense raw data older than `days` to minute values, one hour per transaction
def aggregateRawData(connection, days, stopEvent=None):
    cutoff = _cutoff(days)
    cursor = connection.cursor()
    cursor.execute("SELECT MIN(`time_utc`) FROM `mgfield` WHERE `time_utc` < %s", (cutoff,))
    oldest = cursor.fetchone()[0]
    if oldest is None: return 0

    deleted = 0
    start = oldest.replace(minute=0, second=0, microsecond=0)
    while start < cutoff:
        if stopEvent is not None and stopEvent.is_set(): break
        end = min(start + timedelta(hours=1), cutoff)
        try:
            # aggregation and deletion are committed together, so data is never lost
            cursor.execute(AGGREGATE_SQL, (start, end))
            cursor.execute("DELETE FROM `mgfield` WHERE `time_utc` >= %s AND `time_utc` < %s", (start, end))
            deleted += cursor.rowcount
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        start = end
    return deleted


# delete old monitoring rows in small chunks to keep locks short
def deleteOldStats(connection, days, stopEvent=None):
    cutoff = _cutoff(days)
    cursor = connection.cursor()
    deleted = 0
    for table in STATS_TABLES:
        while not (stopEvent is not None and stopEvent.is_set()):
            cursor.execute("DELETE FROM `" + table + "` WHERE `time_utc` < %s LIMIT " + str(DELETE_CHUNK), (cutoff,))
            connection.commit()
            deleted += cursor.rowcount
            if cursor.rowcount < DELETE_CHUNK: break
    return deleted


def run(connection, rawDataDays, statsDays, stopEvent=None):
    try:
        if rawDataDays > 0:
            count = aggregateRawData(connection, rawDataDays, stopEvent)
            logging.write("[Retention] condensed and removed " + str(count) + " raw rows older than " + str(rawDataDays) + " days")
        if statsDays > 0:
            count = deleteOldStats(connection, statsDays, stopEvent)
            logging.write("[Retention] removed " + str(count) + " monitoring rows older than " + str(statsDays) + " days")
    except Exception:
        logging.writeError("[Retention] cleanup failed, will retry at next run")
        logging.writeExecError(traceback.format_exc())
