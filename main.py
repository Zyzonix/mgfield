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
import time
import threading
from datetime import datetime, timezone
import traceback
import json

# import custom scripts
from scripts.logHandler import logging
from scripts.mysqlHandler import mySQLHandler
from scripts.logHandler import globalVars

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
    
    # check and store values of temperature and sysstats if unsaved data is stored in dataArrayOther
    def checkUnsavedDataAndSave(self):
        sqlCommandsToExecute = {}
        finishedSavings = []

        # get keys (is data so to save)
        for key in dataArrayOther.keys():
            if dataArrayOther[key]: sqlCommandsToExecute[key] = dataArrayOther[key]

        # execute commands
        if sqlCommandsToExecute:
            commandsBeforeSave = str(len(sqlCommandsToExecute.keys()))
            logging.writeDebug("[SQLHandler] Found remaining data to save, commands to execute: " + str(len(sqlCommandsToExecute)))
            for data in sqlCommandsToExecute.keys():
                
                try:
                    sqlCommand, sqlParams = sqlCommandsToExecute[data]
                    self.mySQLCursor.execute(sqlCommand, sqlParams)
                    # when executed successfully remove data from global tmp storage and local dict
                    dataArrayOther.pop(data)
                    finishedSavings.append(data)
                except:
                    logging.writeError("[SQLHandler] Failed to save remaining data")
                    logging.writeError("[SQLHandler] Failed command: " + str(sqlCommandsToExecute[data]))
                    logging.writeExecError(traceback.format_exc())

            # remove from local tmp storage to verify successful write
            for data in finishedSavings: sqlCommandsToExecute.pop(data)

            logging.writeDebug("[SQLHandler] Saved remaining data, before: " + commandsBeforeSave + ", after: " + str(len(sqlCommandsToExecute.keys())))
            logging.writeDebugHigh("[SQLHandler] remaining keys: " + str(sqlCommandsToExecute.keys()))
            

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
        except:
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
        except:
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
        # store all x-,y- and z-values from each measurement
        try:
            rows = []
            sqlCommand = None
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

            # one batch insert instead of one statement per measurement
            self.mySQLCursor.executemany(sqlCommand, rows)

        except:
            logging.writeError("[MGField] Failed to store measurement data (x-,y-,-z-values) to SQL server")
            logging.writeExecError(traceback.format_exc())
            # do not commit a partially written data set
            try: self.mySQLConnection.rollback()
            except: logging.writeExecError(traceback.format_exc())

        # before committing everything check for unsaved SysStats and Temperature data
        try:
            mgfield.checkUnsavedDataAndSave(self)
        except:
            logging.writeError("[SQLHandler] Failed to save temperature/SysStats data to SQL server")
            logging.writeExecError(traceback.format_exc())
        
        # commit data 
        try: self.mySQLConnection.commit()
        except:
            logging.writeError("[MGField] Failed to commit data to SQL server")
            logging.writeExecError(traceback.format_exc())
        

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
        except:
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

    
    # function that will automatically be started as thread 
    # to collect MGField data
    def runnerMGField(self, rerunInterval, measurementInterval, numberOfValuesToCollect):

        # initialize rerun of this thread
        threading.Timer(rerunInterval, mgfield.runnerMGField, [self, rerunInterval, measurementInterval, numberOfValuesToCollect]).start()

        logging.writeDebug("[MGField] registered rerun of MGField in " + str(rerunInterval) + " seconds")
        threading.Thread(target=mgfield.mgFieldDataCollector, args=(self, rerunInterval, measurementInterval, numberOfValuesToCollect)).start()


    # function that will automatically be started as thread 
    # to collect sysStats data
    def runnerSysStats(self, sysstatsCollectionInterval):

        # initialize rerun of thread
        threading.Timer(sysstatsCollectionInterval, mgfield.runnerSysStats, [self, sysstatsCollectionInterval]).start()
        
        logging.writeDebug("[SysStats] registered rerun of SysStats in " + str(sysstatsCollectionInterval) + " seconds")
        threading.Thread(target=mgfield.sysStatsDataCollector, args=(self,)).start()


    # function that will automatically be started as thread 
    # to collect temperature data
    def runnerTemperature(self, temperatureCollectionInterval):
        
        # initialize rerun of thread
        threading.Timer(temperatureCollectionInterval, mgfield.runnerTemperature, [self, temperatureCollectionInterval]).start()
        
        logging.writeDebug("[Temperature] registered rerun of temperatureCollection in " + str(temperatureCollectionInterval) + " seconds")
        threading.Thread(target=mgfield.temperatureDataCollector, args=(self,)).start()

    # monitor running threads for debugging purposes
    def threadWatcher(self):
        while True: 
            threadInfoList = threading.enumerate()
            logging.writeDebug("[ThreadWatcher] Currently running threads/timers: " + str(len(threadInfoList)))
            logging.writeDebugHigh("Type | Thread-Name | is_stopped | ident | native_id")
            for thread in threadInfoList:
                logging.writeDebugHigh("[ThreadWatcher] " + thread.__class__.__name__ + ", " + str(vars(thread)["_name"]) + ", " + str(vars(thread)["_is_stopped"]) + ", " + str(vars(thread)["_ident"]) + ", " + str(vars(thread)["_native_id"]))
            time.sleep(self.threadWatcherInterval)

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

        except:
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

        # open mySQL connection
        self.mySQLConnection = mySQLHandler.openConnection(self)
        
        # if connection fails, return
        if not self.mySQLConnection: 
            logging.writeError("failed connecting to mySQL server, check config - exiting.")
            return
        
        # get cursor
        self.mySQLCursor = self.mySQLConnection.cursor()
        logging.write("Connected successfully to mySQL server and database")

        # wait until timestamp xx:xx:xx.000 is reached --> to make data more easy comparable with other stations
        # sleep until the next full second instead of busy-waiting
        time.sleep(1 - (time.time() % 1))

        # start data collection
        threading.Thread(target=mgfield.runnerMGField, args=[self, rerunInterval, self.measurementInterval, self.numberOfValuesToCollect]).start()
        threading.Thread(target=mgfield.runnerSysStats, args=[self, self.sysstatsCollectionInterval]).start()
        if self.temperatureCollectionEnabled: mgfield.runnerTemperature(self, self.temperatureCollectionInterval)
        mgfield.threadWatcher(self)

# initialize script
if __name__ == "__main__":
    mgfield()   
