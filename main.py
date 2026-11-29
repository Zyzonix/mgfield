#!/usr/bin/env python3
#!/usr/bin/env python3
#
# written by ZyzonixDev
# published by ZyzonixDevelopments
#
# Copyright (c) 2024 ZyzonixDevelopments
#
# date created  | 29-03-2024 14:45:57
# 
# file          | main.py
# project       | mgfield
# version       | 1.1.0
#
import os
import signal
import time
import threading
from datetime import datetime, timezone
import traceback
import json

# import custom scripts
from scripts.logHandler import logging
from scripts.mysqlHandler import mySQLHandler
from scripts.logHandler import globalVars
from scripts import spool
from scripts import retention

# config lookup order: environment variable MGFIELD_CONFIG, /etc/mgfield, legacy path
CONFIG_CANDIDATES = [
    os.environ.get("MGFIELD_CONFIG"),
    "/etc/mgfield/config.json",
    "/root/.config/mgfield/config.json"
]

# static public storage
dataArray = {}
# temp storage for temperature and SysStats, to save it when saving MGField data; prevents complications with mySQL connection
dataArrayOther = {}

# set on SIGTERM/SIGINT, all loops stop and running data sets are finished and stored
stopEvent = threading.Event()
# upper limit of buffered monitoring statements while the database is unreachable
MAX_PENDING_COMMANDS = 5000

# storage for sql-Table names
class sqlTableNames():
    # sql table names
    mgfield = "mgfield"
    sysstats = "sysstats"
    netstats = "netstats"
    temperature = "temperature"

# main class
class mgfield():

    # delete data when stored to mysql
    def cleanupDataArray(startTime):
        currentDataSets = str(len(dataArray.keys()))
        logging.writeDebug("[MGField] cleaning up dataArray, current dataSets: " + currentDataSets + ", removing: " + str(startTime))
        dataArray.pop(startTime)
        remainingDataSets = str(len(dataArray.keys()))
        logging.writeDebugHigh("[MGField] remaining dataSets in dataArray: " + remainingDataSets + " (" + str(list(dataArray.keys())) + ")")
    
    # execute buffered temperature and sysstats statements, returns keys that were executed
    # (removed from the buffer by the caller after a successful commit)
    def checkUnsavedDataAndSave(self):
        finishedSavings = []
        for key, command in list(dataArrayOther.items()):
            if not command: continue
            try:
                sqlCommand, sqlParams = command
                self.mySQLCursor.execute(sqlCommand, sqlParams)
                finishedSavings.append(key)
            except Exception:
                logging.writeError("[SQLHandler] Failed to save remaining data")
                logging.writeError("[SQLHandler] Failed command: " + str(command))
                logging.writeExecError(traceback.format_exc())

        if finishedSavings: logging.writeDebug("[SQLHandler] Executed " + str(len(finishedSavings)) + " buffered commands")
        return finishedSavings

    # drop the oldest buffered statements if the database is unreachable for a long time
    def trimPendingData():
        excess = len(dataArrayOther) - MAX_PENDING_COMMANDS
        if excess > 0:
            for key in list(dataArrayOther.keys())[:excess]: dataArrayOther.pop(key, None)
            logging.writeError("[SQLHandler] too many unsaved statements, dropped " + str(excess) + " oldest")

    # prepare data storing for system statistics --> save it to dataArray; make it storeable later
    def storeSysStatsData(self, measurementTimeUTC, measurementTimeLocal, cpuData, memData, netData, sensData, uptimeData):
        formattedTimestampUTC = mySQLHandler.formatDate(measurementTimeUTC)
        
        # build dataString for sqlCommand builder
        # sysData table
        sysDataValues = [str(measurementTimeLocal)]
        for key in cpuData.keys(): sysDataValues.append(cpuData[key])
        for key in memData.keys(): sysDataValues.append(memData[key])
        for key in sensData.keys(): sysDataValues.append(sensData[key])
        for key in uptimeData.keys(): sysDataValues.append(uptimeData[key])

        # netData table
        netDataValues = [str(measurementTimeLocal)]
        for key in netData.keys(): netDataValues.append(netData[key])
        
        try:
            sysStatsSQLCommand = mySQLHandler.commandBuilder(sqlTableNames.sysstats, formattedTimestampUTC, sysDataValues)
            netStatsSQLCommand = mySQLHandler.commandBuilder(sqlTableNames.netstats, formattedTimestampUTC, netDataValues)

            # save SQL commands
            dataArrayOther["sysstats_" + str(formattedTimestampUTC)] = sysStatsSQLCommand
            dataArrayOther["netstats_" + str(formattedTimestampUTC)] = netStatsSQLCommand

            logging.writeDebugHigh("[SysStats] Saved SQL commands of SysStats and NetStats")
        except Exception:
            logging.writeError("[SysStats] Failed to build SQL commands for SysStats and NetStats")
            logging.writeExecError(traceback.format_exc())

    # prepare data storing for temperature values
    def storeTemperatureData(self, measurementTimeUTC, measurementTimeLocal, temperatureValue):
        formattedTimestampUTC = mySQLHandler.formatDate(measurementTimeUTC)
        formattedTimestampLocal = mySQLHandler.formatDate(measurementTimeLocal)
        try:
            temperatureSQLCommand = mySQLHandler.commandBuilder(sqlTableNames.temperature, formattedTimestampUTC, [str(formattedTimestampLocal), temperatureValue])
        
            dataArrayOther["temperature_" + str(formattedTimestampUTC)] = temperatureSQLCommand
            logging.writeDebugHigh("[Temperature] Saved SQL commands of Temperature")
        except Exception:
            logging.writeError("[Temperature] Failed to SQL command for temperature")
            logging.writeExecError(traceback.format_exc())

    # prepare data storing and calculation for MGField values
    def storeMGFieldData(self, numberOfValuesToCollect, startTime, startTimeLocal):
        logging.write("[MGField] storing data for timestamp: " + str(startTime))

        measuredValuesList = []
        # validate that enough data has been collected
        for key in dataArray[startTime].keys(): measuredValuesList.append(key)
        
        if not len(measuredValuesList) == numberOfValuesToCollect:
            logging.writeError("[MGField] data set: " + str(startTime) + " is malformed - expected " + str(numberOfValuesToCollect) + " values, got " + str(len(dataArray[startTime].keys())))
            return

        # mySQL boolean 0(false)/1(true)
        firstValueNotWritten = 1
        rows = []
        sqlCommand = None
        try:
            # for each measurement collect all required data and format it to make it storeable
            for timestamp in measuredValuesList:
                measurement = dataArray[startTime][timestamp]
                formattedTimestampLong = mySQLHandler.formatDateLong(timestamp)
                values = [
                    measurement["startTimeThreadLocal"],
                    measurement["x_value"],
                    measurement["y_value"],
                    measurement["z_value"],
                    measurement["out_value"],
                    measurement["measurement_duration"],
                    firstValueNotWritten
                ]
                sqlCommand, sqlParams = mySQLHandler.commandBuilder(sqlTableNames.mgfield, formattedTimestampLong, values)
                rows.append(sqlParams)
                firstValueNotWritten = 0
        except Exception:
            logging.writeError("[MGField] Failed to prepare measurement data for storing")
            logging.writeExecError(traceback.format_exc())
            mgfield.cleanupDataArray(startTime)
            return

        # only one thread may use the database connection at a time
        with self.dbLock:
            connected = mySQLHandler.ensureConnection(self)
            stored = False

            if connected:
                # replay data that could not be stored earlier
                spool.drain(self.spoolPath, self.mySQLConnection, self.mySQLCursor)
                try:
                    # one batch insert instead of one statement per measurement
                    self.mySQLCursor.executemany(sqlCommand, rows)
                    stored = True
                except Exception:
                    logging.writeError("[MGField] Failed to store measurement data (x-,y-,-z-values) to SQL server")
                    logging.writeExecError(traceback.format_exc())
                    # do not commit a partially written data set
                    try: self.mySQLConnection.rollback()
                    except Exception: logging.writeExecError(traceback.format_exc())

                if stored:
                    # before committing everything check for unsaved SysStats and Temperature data
                    try:
                        finished = mgfield.checkUnsavedDataAndSave(self)
                        self.mySQLConnection.commit()
                        for key in finished: dataArrayOther.pop(key, None)
                    except Exception:
                        stored = False
                        logging.writeError("[MGField] Failed to commit data to SQL server")
                        logging.writeExecError(traceback.format_exc())
                        try: self.mySQLConnection.rollback()
                        except Exception: logging.writeExecError(traceback.format_exc())

            # database unreachable or write failed: keep the data on disk
            if not stored:
                spool.append(self.spoolPath, self.spoolMaxBytes, sqlCommand, rows, many=True)

            mgfield.trimPendingData()


        # finally remove this data set from dataArray to remove garbage
        mgfield.cleanupDataArray(startTime)

    # selects and sets data sources
    def setDataSources(self):
        if self.useVirtualEnvironment:
            logging.writeDebug("Using virtual sensors")
            from scripts.virtualSensor import virtualSensor
            self.dataSource = getattr(virtualSensor, "sensor")
            self.temperatureSource = getattr(virtualSensor, "temperatureSensor")

        else:
            logging.writeDebug("Using physical sensors")
            from scripts.physicalSensor import physicalSensor
            from scripts.virtualSensor import virtualSensor
            self.dataSource = getattr(physicalSensor, "sensor")
            self.temperatureSource = getattr(physicalSensor, "temperatureSensor")
        
        from scripts.systemMonitoring import systemMonitoring
        self.memStatsSource = getattr(systemMonitoring, "mem")
        self.cpuStatsSource = getattr(systemMonitoring, "cpu")
        self.netStatsSource = getattr(systemMonitoring, "net")
        self.sensStatsSource = getattr(systemMonitoring, "internalTemperatureSensors")
        self.uptimeStatsSource = getattr(systemMonitoring, "uptime")


    # will be started as thread, collects data and saves to global var
    def mgFieldDataCollectorThread(self, startTime):

        startTimeThreadRaw = time.time()

        # time when this thread is started
        startTimeThread = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S.%f")
        startTimeThreadLocal = datetime.now().strftime("%Y-%m-%d_%H-%M-%S.%f")

        # get data
        try:
            dataFromSensor = self.dataSource()
        except Exception:
            logging.writeError("[MGField] Failed to read data from sensor")
            logging.writeExecError(traceback.format_exc())
            return

        # extract data and save it to correct locations
        dataArray[startTime][startTimeThread] = {} 
        dataArray[startTime][startTimeThread]["startTimeThreadLocal"] = str(startTimeThreadLocal)
        dataArray[startTime][startTimeThread]["x_value"] = dataFromSensor[0]
        dataArray[startTime][startTimeThread]["y_value"] = dataFromSensor[1]
        dataArray[startTime][startTimeThread]["z_value"] = dataFromSensor[2]
        dataArray[startTime][startTimeThread]["out_value"] = dataFromSensor[3]
        
        # save endTimeThread to calculate 
        endTimeThreadRaw = time.time()
        dataArray[startTime][startTimeThread]["measurement_duration"] = str(endTimeThreadRaw - startTimeThreadRaw)
        logging.writeDebugHigh("[MGField] gettting data for measurement '" + str(startTimeThread) + "' took " + str(endTimeThreadRaw - startTimeThreadRaw) + "ms")

    
    # collects data from MGField sensor
    def mgFieldDataCollector(self, rerunInterval, measurementInterval, numberOfValuesToCollect):

        startTimeRaw = time.time()
        # time when one measurement interval is started
        startTime = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S.%f")
        startTimeLocal = datetime.now().strftime("%Y-%m-%d_%H-%M-%S.%f")
        dataArray[startTime] = {}
        logging.write("[MGField] started interval at " + startTime)

        threads = []
        # absolute schedule instead of relative sleeps, so the timing does not drift
        nextTick = time.monotonic()
        for task in range(numberOfValuesToCollect):
            thread = threading.Thread(target=mgfield.mgFieldDataCollectorThread, args=(self,startTime))
            thread.start()
            threads.append(thread)
            nextTick += measurementInterval
            delay = nextTick - time.monotonic()
            if delay > 0: time.sleep(delay)

        # wait until all threads are finished
        for thread in threads:
            thread.join()

        # save time when finished, to calc delta of measurement
        finishedTimeRaw = time.time()

        time_delta = round(finishedTimeRaw - startTimeRaw - rerunInterval, 5)
        logging.writeDebug("[MGField] collecting data for " + str(startTime) + " took " + str(finishedTimeRaw - startTimeRaw) + " s, expected: " + str(rerunInterval) + " (delta: " + str(time_delta) + ")\n")
        mgfield.storeMGFieldData(self, numberOfValuesToCollect, startTime, startTimeLocal)


    # collects system and network data
    def sysStatsDataCollector(self):
        targets = {"target1":self.target1, "target2":self.target2, "target3":self.target3}
        measurementTimeUTC = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
        measurementTimeLocal = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        cpuData = self.cpuStatsSource()
        memData = self.memStatsSource()
        netData = self.netStatsSource(targets)
        sensData = self.sensStatsSource()
        uptimeData = self.uptimeStatsSource()
        logging.write("[SysStats] collected system statistics successfully")

        mgfield.storeSysStatsData(self, measurementTimeUTC, measurementTimeLocal, cpuData, memData, netData, sensData, uptimeData)


    # collects data from temperature sensor
    def temperatureDataCollector(self):
        measurementTimeUTC = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
        measurementTimeLocal = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        temperatureValue = self.temperatureSource(self)
        logging.write("[Temperature] got " + str(temperatureValue) + "°C as value")

        mgfield.storeTemperatureData(self, measurementTimeUTC, measurementTimeLocal, temperatureValue)

    
    # runs a job and logs instead of dying silently
    def safeRun(name, job, args):
        try: job(*args)
        except Exception:
            logging.writeError("[" + name + "] job failed")
            logging.writeExecError(traceback.format_exc())

    # runs a job every `interval` seconds on an absolute clock (no drift).
    # If the previous run is still active the new run is skipped instead of piling up threads.
    def runPeriodic(name, interval, job, args, initialDelay=0):
        nextRun = time.monotonic() + initialDelay
        if stopEvent.wait(initialDelay): return
        running = None
        while not stopEvent.is_set():
            if running is not None and running.is_alive():
                logging.writeError("[" + name + "] previous run still active, skipping this interval")
            else:
                logging.writeDebug("[" + name + "] starting run, next in " + str(interval) + " seconds")
                running = threading.Thread(target=mgfield.safeRun, args=(name, job, args), name=name)
                running.start()
            nextRun += interval
            if stopEvent.wait(max(0, nextRun - time.monotonic())): break

    # removes/condenses old data, uses its own connection
    def retentionJob(self):
        connection = mySQLHandler.openConnection(self)
        if not connection:
            logging.writeError("[Retention] no database connection, skipping run")
            return
        try: retention.run(connection, self.rawDataDays, self.statsDays, stopEvent)
        finally: connection.close()

    # monitor running threads for debugging purposes
    def threadWatcher(self):
        while not stopEvent.is_set():
            threadInfoList = threading.enumerate()
            logging.writeDebug("[ThreadWatcher] Currently running threads/timers: " + str(len(threadInfoList)))
            logging.writeDebugHigh("Type | Thread-Name | is_alive | ident | native_id")
            for thread in threadInfoList:
                logging.writeDebugHigh("[ThreadWatcher] " + thread.__class__.__name__ + ", " + str(thread.name) + ", " + str(thread.is_alive()) + ", " + str(thread.ident) + ", " + str(thread.native_id))
            stopEvent.wait(self.threadWatcherInterval)

    # import config from file
    def importConfig(self):
        self.configPath = next((path for path in CONFIG_CANDIDATES if path and os.path.isfile(path)), None)
        try:
            if not self.configPath: raise FileNotFoundError("no config file found in: " + str([p for p in CONFIG_CANDIDATES if p]))
            with open(self.configPath) as configFile:
                configContent = json.load(configFile)
            self.version = configContent["version"]
            self.measurementInterval = configContent["measurement"]["measurementInterval"]
            self.numberOfValuesToCollect = configContent["measurement"]["numberOfValuesToCollect"]
            self.useVirtualEnvironment = bool(configContent["measurement"]["useVirtualEnvironment"])
            self.temperatureCollectionEnabled = bool(configContent["measurement"]["temperatureCollectionEnabled"])
            self.temperatureCollectionInterval = configContent["measurement"]["temperatureCollectionInterval"]
            self.temperatureSensorPath = configContent["measurement"]["temperatureSensorPath"]
            self.sysstatsCollectionInterval = configContent["monitoring"]["sysstats"]["sysstatsCollectionInterval"]
            self.threadWatcherInterval = configContent["monitoring"]["sysstats"]["threadWatcherInterval"]
            self.target1 = configContent["monitoring"]["network"]["target1"]
            self.target2 = configContent["monitoring"]["network"]["target2"]
            self.target3 = configContent["monitoring"]["network"]["target3"]
            debugSetting = bool(configContent["logging"]["debuggingEnabled"])
            debugHighSetting = bool(configContent["logging"]["higherDebugLevelEnabled"])
            # set both log variables globally
            globalVars(debugSetting, debugHighSetting)
            self.mysqlServerIP = configContent["mysql"]["mysqlServerIP"]
            self.mysqlUsername = configContent["mysql"]["mysqlUsername"]
            self.mysqlPassword = configContent["mysql"]["mysqlPassword"]
            self.mysqlDatabaseName = configContent["mysql"]["mysqlDatabaseName"]
            # optional sections, old config files keep working with these defaults
            retentionConfig = configContent.get("retention", {})
            self.rawDataDays = int(retentionConfig.get("rawDataDays", 90))
            self.statsDays = int(retentionConfig.get("statsDays", 365))
            self.retentionIntervalHours = int(retentionConfig.get("runIntervalHours", 24))
            bufferConfig = configContent.get("buffer", {})
            self.spoolPath = bufferConfig.get("spoolPath", "/var/lib/mgfield/spool.jsonl")
            self.spoolMaxBytes = int(bufferConfig.get("maxSpoolMB", 50)) * 1024 * 1024

        except Exception:
            logging.writeError("Failed to load config file from: " + str(self.configPath))
            logging.writeExecError(traceback.format_exc())
            return False
        return True

    def __init__(self):
        logging.write("--------[INITIALIZING]--------")
        logging.write("Starting MGFieldPy data collection")
        
        # load config, return if fails
        logging.write("Reading config...")
        configResult = mgfield.importConfig(self)
        if not configResult: return
        logging.writeDebug("Running version: " + str(self.version))
        logging.write("Setting datasource...")
        mgfield.setDataSources(self)

        # calculate interval of seconds until rerun
        rerunInterval = self.measurementInterval*self.numberOfValuesToCollect

        # stop cleanly on SIGTERM (systemd stop) and Ctrl+C: running data sets are finished and stored
        signal.signal(signal.SIGTERM, lambda signum, frame: stopEvent.set())
        signal.signal(signal.SIGINT, lambda signum, frame: stopEvent.set())

        self.dbLock = threading.Lock()

        # open mySQL connection; if it fails data is buffered on disk and the connection is retried later
        self.mySQLConnection = mySQLHandler.openConnection(self) or None
        if self.mySQLConnection:
            logging.write("Connected successfully to mySQL server and database")
        else:
            logging.writeError("failed connecting to mySQL server, measurements will be buffered until it is reachable")

        # wait until timestamp xx:xx:xx.000 is reached --> to make data more easy comparable with other stations
        # sleep until the next full second instead of busy-waiting
        stopEvent.wait(1 - (time.time() % 1))

        # start data collection
        schedulers = [
            threading.Thread(target=mgfield.runPeriodic, args=("MGField", rerunInterval, mgfield.mgFieldDataCollector, (self, rerunInterval, self.measurementInterval, self.numberOfValuesToCollect)), name="scheduler-mgfield"),
            threading.Thread(target=mgfield.runPeriodic, args=("SysStats", self.sysstatsCollectionInterval, mgfield.sysStatsDataCollector, (self,)), name="scheduler-sysstats")
        ]
        if self.temperatureCollectionEnabled:
            schedulers.append(threading.Thread(target=mgfield.runPeriodic, args=("Temperature", self.temperatureCollectionInterval, mgfield.temperatureDataCollector, (self,)), name="scheduler-temperature"))
        if self.rawDataDays > 0 or self.statsDays > 0:
            schedulers.append(threading.Thread(target=mgfield.runPeriodic, args=("Retention", self.retentionIntervalHours * 3600, mgfield.retentionJob, (self,), 300), name="scheduler-retention"))
        for scheduler in schedulers: scheduler.start()

        mgfield.threadWatcher(self)

        # shutdown: wait for schedulers and running jobs (a started data set is completed and stored)
        logging.write("Stopping, waiting for running jobs...")
        for thread in threading.enumerate():
            if thread is not threading.current_thread() and not thread.daemon: thread.join()
        try:
            if self.mySQLConnection: self.mySQLConnection.close()
        except Exception: pass
        logging.write("Stopped")

# initialize script
if __name__ == "__main__":
    mgfield()   
