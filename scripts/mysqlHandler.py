#!/usr/bin/env python3
#
# written by ZyzonixDev
# published by ZyzonixDevelopments
#
# Copyright (c) 2024 ZyzonixDevelopments
#
# date created  | 29-03-2024 15:08:27
# 
# file          | scripts/mysqlHandler.py
# project       | mgfield
# file version  | 1.0
#
import mysql.connector
import traceback

# custom scripts
from scripts.logHandler import logging


mysqlTableTemplates = {
    "mgfield" : "`mgfield`(`time_utc`, `time_local`, `x_value`, `y_value`, `z_value`, `out_value`, `measurement_duration`, `start_avg`) ",
    "netstats" : "`netstats`(`time_utc`, `time_local`, `hostname`, `local_ip`, `packets_sent`, `packets_recv`, `errin`, `errout`, `dropin`, `dropout`, `target1`, `target2`, `target3`) ",
    "sysstats" : "`sysstats`(`time_utc`, `time_local`, `cpu_speed`, `cpu_usage`, `cpu_ctx_switches`, `cpu_interrupts`, `cpu_soft_interrupts`, `ram_total`, `ram_free`, `ram_used`, `ram_cached`, `ram_free_wcache_perc`, `ram_free_wocache_perc`, `cpu_thermal`, `uptime`) ",
    "temperature" : "`temperature`(`time_utc`, `time_local`, `temperature_value`) "
}

# connection handler
class mySQLHandler():

    # create db connection
    def openConnection(self):
        
        try:
            # try creating a connection
            serverConnection = mysql.connector.connect(
                host = self.mysqlServerIP,
                user = self.mysqlUsername,
                password = self.mysqlPassword,
                database = self.mysqlDatabaseName,
                connection_timeout = 10
            )

        except Exception:
            logging.writeExecError(traceback.format_exc())
            return False

        if serverConnection.is_connected(): return serverConnection
        else: return False

    # make sure the connection is alive (reconnects if needed) and a fresh cursor is available
    def ensureConnection(self):
        try:
            if getattr(self, "mySQLConnection", None) is None:
                self.mySQLConnection = mySQLHandler.openConnection(self) or None
                if self.mySQLConnection is None: return False
            elif not self.mySQLConnection.is_connected():
                self.mySQLConnection.ping(reconnect=True, attempts=3, delay=1)
            self.mySQLCursor = self.mySQLConnection.cursor()
            return True
        except Exception:
            logging.writeError("[SQLHandler] database connection lost, could not reconnect")
            logging.writeExecError(traceback.format_exc())
            return False

    # format timestamp to make it readable for grafana
    # required final format e.g. 2023-12-03 12:44:02
    def formatDate(date):
        dateSplit = date.split("_")
        formattedDate = dateSplit[0]
        formattedTime = dateSplit[1].replace("-", ":")
        if "." in formattedTime: formattedTime = formattedTime.split(".")[0]
        formattedTimestamp = formattedDate + " " + formattedTime
        return formattedTimestamp

    # leave microseconds at the end
    def formatDateLong(date):
        dateSplit = date.split("_")
        formattedDate = dateSplit[0]
        formattedTime = dateSplit[1].replace("-", ":")
        formattedTimestamp = formattedDate + " " + formattedTime
        return formattedTimestamp
    
    # build parametrized mySQL insert command
    # returns (sql, params); None values are stored as NULL
    def commandBuilder(table, time, values):
        placeholders = ", ".join(["%s"] * (len(values) + 1))
        sqlCommand = "INSERT INTO " + mysqlTableTemplates[table] + "VALUES (" + placeholders + ")"

        logging.writeDebugHigh("[SQLHandler] Build SQL command for " + str(time) + " and table: " + table + " successfully")
        return sqlCommand, (time, *values)
